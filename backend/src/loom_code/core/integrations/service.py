import logging
import re
from collections.abc import Sequence
from typing import Protocol

from langchain.tools import BaseTool

from ..integrations.store import Instance, NameTakenError
from ..security.encryption import DecryptionError
from ..variables.dto import Variable
from .base import (
    GetValue,
    Integration,
    IntegrationError,
    IntegrationField,
    IntegrationStatus,
    is_change,
)
from .dto import InstanceSettings

logger = logging.getLogger(__name__)


class VariableReader(Protocol):
    def get(self, name: str) -> Variable | None: ...


class InstanceStoreProtocol(Protocol):
    def list_instances(self) -> list[Instance]: ...

    def create(self, integration_id: str, settings: InstanceSettings) -> str: ...

    def update(self, instance_id: str, settings: InstanceSettings) -> bool: ...

    def delete(self, instance_id: str) -> bool: ...


class InstanceError(Exception):
    """Why an instance can't be saved."""


def _check_template(integration: Integration):
    if not re.fullmatch(r"[a-z][a-z0-9_]*", integration.id):
        raise ValueError(f"Invalid integration ID: {integration.id!r}")
    keys = [field.key for field in integration.fields]
    if len(set(keys)) != len(keys):
        raise ValueError(f"Each {integration.id} field needs its own key")
    for field in integration.fields:
        if not re.fullmatch(r"[a-z][a-z0-9_]*", field.key):
            raise ValueError(f"Invalid {integration.id} field: {field.key!r}")
        if field.secret and field.default is not None:
            raise ValueError(f"{integration.id} can't have a default {field.key}")


def get_tool_prefix(integration_id: str, slug: str) -> str:
    return f"{integration_id}_{slug}_"


def get_tool_name(integration_id: str, slug: str, name: str) -> str:
    return get_tool_prefix(integration_id, slug) + name.removeprefix(
        f"{integration_id}_"
    )


def _create_template_tools(
    integration: Integration, get_value: GetValue
) -> list[BaseTool]:
    tools = integration.create_tools(get_value)
    names = [tool.name for tool in tools]
    if len(set(names)) != len(names) or not all(
        name.startswith(f"{integration.id}_") for name in names
    ):
        raise ValueError(
            f"Each {integration.id} tool needs its own name, starting with {integration.id}_"
        )
    return tools


def _no_value(key: str) -> str:
    raise IntegrationError("There's no instance")


class IntegrationService:
    """Gives the agent the tools of each enabled instance. Secret fields reference a
    saved secret; other fields are stored directly on the instance."""

    def __init__(
        self,
        integrations: Sequence[Integration],
        instance_store: InstanceStoreProtocol,
        variables: VariableReader,
    ):
        for integration in integrations:
            _check_template(integration)
        self._integrations = {
            integration.id: integration for integration in integrations
        }
        if len(self._integrations) != len(integrations):
            raise ValueError("Each integration needs its own ID")
        self._instances = instance_store
        self._variables = variables

    def _read_secret(self, field: IntegrationField, name: str | None) -> str:
        if name is None:
            raise IntegrationError(f"{field.label} isn't linked")
        try:
            saved = self._variables.get(name)
        except DecryptionError as e:
            raise IntegrationError(str(e)) from e
        if saved is None:
            raise IntegrationError(f"{name} isn't saved")
        if not saved.secret:
            raise IntegrationError(f"{name} has to be a secret")
        return saved.value

    def _value(
        self, field: IntegrationField, secrets: dict[str, str], static: dict[str, str]
    ) -> str:
        if field.secret:
            return self._read_secret(field, secrets.get(field.key))
        value = static.get(field.key)
        if value is None:
            if field.default is None:
                raise IntegrationError(f"{field.label} isn't set")
            return field.default
        return value

    def _problems(
        self, integration: Integration, secrets: dict[str, str], static: dict[str, str]
    ) -> list[str]:
        problems = []
        for field in integration.fields:
            try:
                self._value(field, secrets, static)
            except IntegrationError as e:
                problems.append(str(e))
        return problems

    def _create_instance_tools(
        self, integration: Integration, instance: Instance
    ) -> list[BaseTool]:
        fields = {field.key: field for field in integration.fields}

        def get_value(key: str) -> str:
            if key not in fields:
                raise IntegrationError(f"{integration.id} doesn't have a {key} field")
            return self._value(fields[key], instance.secrets, instance.static)

        tools = _create_template_tools(integration, get_value)
        for tool in tools:
            tool.name = get_tool_name(integration.id, instance.slug, tool.name)
            tool.description = (
                f"[{integration.name}: {instance.name}] {tool.description}"
            )
        return tools

    def create_tools(self) -> list[BaseTool]:
        """Skips instances that aren't set up or don't work, so that the agent can still
        work without them."""
        tools: dict[str, BaseTool] = {}
        for instance in self._instances.list_instances():
            integration = self._integrations.get(instance.integration_id)
            if integration is None or instance.status != IntegrationStatus.ENABLED:
                continue
            label = f"{instance.name} of integration {integration.id}"
            if problems := self._problems(
                integration, instance.secrets, instance.static
            ):
                logger.warning("Skipped %s: %s", label, "; ".join(problems))
                continue
            try:
                created = {
                    tool.name: tool
                    for tool in self._create_instance_tools(integration, instance)
                }
            except Exception:
                logger.exception("Could not create the tools of %s", label)
                continue
            if taken := tools.keys() & created.keys():
                logger.warning(
                    "Skipped %s: another instance has %s", label, ", ".join(taken)
                )
                continue
            tools |= created
        return list(tools.values())

    def list_integrations(self) -> list[dict]:
        instances = self._instances.list_instances()
        return [
            self._describe(
                integration,
                [i for i in instances if i.integration_id == integration.id],
            )
            for integration in self._integrations.values()
        ]

    def _describe(self, integration: Integration, instances: list[Instance]) -> dict:
        try:
            tools = _create_template_tools(integration, _no_value)
        except Exception:
            logger.exception("Could not list the tools of %s", integration.id)
            tools = []
        return {
            "id": integration.id,
            "name": integration.name,
            "category": integration.category,
            "summary": integration.summary,
            "description": integration.description,
            "fields": [
                {
                    "key": field.key,
                    "label": field.label,
                    "description": field.description,
                    "secret": field.secret,
                    "required": field.default is None,
                    "default": field.default,
                }
                for field in integration.fields
            ],
            "tools": [
                {
                    "name": tool.name,
                    "description": tool.description,
                    "makes_changes": is_change(tool),
                }
                for tool in tools
            ],
            "instances": [
                {
                    "id": instance.id,
                    "name": instance.name,
                    "status": instance.status,
                    "secrets": instance.secrets,
                    "static": instance.static,
                    "tool_prefix": get_tool_prefix(integration.id, instance.slug),
                    "problems": self._problems(
                        integration, instance.secrets, instance.static
                    ),
                }
                for instance in instances
            ],
        }

    def _check(self, integration: Integration, settings: InstanceSettings):
        keys = {field.key for field in integration.fields}
        secret_keys = {f.key for f in integration.fields if f.secret}
        for key in settings.secrets:
            if key not in keys:
                raise InstanceError(f"{integration.name} doesn't have a {key} field")
            if key not in secret_keys:
                raise InstanceError(f"{integration.name}'s {key} isn't a secret")
        for key in settings.static:
            if key not in keys:
                raise InstanceError(f"{integration.name} doesn't have a {key} field")
            if key in secret_keys:
                raise InstanceError(f"{integration.name}'s {key} is a secret")
        # It can always be disabled, or saved to finish later
        if settings.status == IntegrationStatus.ENABLED and (
            problems := self._problems(integration, settings.secrets, settings.static)
        ):
            raise InstanceError("; ".join(problems))

    def create_instance(
        self, integration_id: str, settings: InstanceSettings
    ) -> str | None:
        """Returns its ID, or None if there's no such integration. Raises InstanceError
        if it can't be saved."""
        integration = self._integrations.get(integration_id)
        if integration is None:
            return None
        self._check(integration, settings)
        try:
            return self._instances.create(integration_id, settings)
        except NameTakenError as e:
            raise _name_taken(integration, settings) from e

    def update_instance(self, instance_id: str, settings: InstanceSettings) -> bool:
        """Returns False if it doesn't exist. Raises InstanceError if it can't be saved."""
        integration = next(
            (
                self._integrations.get(instance.integration_id)
                for instance in self._instances.list_instances()
                if instance.id == instance_id
            ),
            None,
        )
        if integration is None:
            return False
        self._check(integration, settings)
        try:
            return self._instances.update(instance_id, settings)
        except NameTakenError as e:
            raise _name_taken(integration, settings) from e

    def delete_instance(self, instance_id: str) -> bool:
        """Returns False if it doesn't exist."""
        return self._instances.delete(instance_id)


def _name_taken(integration: Integration, settings: InstanceSettings) -> InstanceError:
    return InstanceError(
        f"There's already an instance of {integration.name} with the same name as"
        f" {settings.name}, or one that's too similar"
    )
