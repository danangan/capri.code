package agent

import (
	"fmt"
	"strings"
)

// SignatureIDLength is how many characters of an id the signature shows as its link text.
// It's for the eye only: the link itself carries the full id.
const SignatureIDLength = 5

// SignatureID is the short form of a task's, run's or chat's id that the pull request
// signature shows.
func SignatureID(id string) string {
	if len(id) <= SignatureIDLength {
		return id
	}
	return id[:SignatureIDLength]
}

// TaskRunSignature is the pull request signature of a task run: the task it belongs to and
// the run itself, each linking to its page in Capri.
func TaskRunSignature(taskID, runID string) string {
	return signature(
		fmt.Sprintf("Task: [%s](capri://tasks/%s)", SignatureID(taskID), taskID),
		fmt.Sprintf("Run: [%s](capri://runs/%s)", SignatureID(runID), runID),
	)
}

// ChatSignature is the pull request signature of a chat, linking to the chat.
func ChatSignature(chatID string) string {
	return signature(fmt.Sprintf("Chat: [%s](capri://chats/%s)", SignatureID(chatID), chatID))
}

// signature fills the rule's lines. The agent copies them as they are, so an id that isn't
// in the prompt is an id it can't get wrong.
func signature(lines ...string) string {
	return FillPrompt(PRSignaturePrompt, map[string]string{"lines": strings.Join(lines, "\n")})
}
