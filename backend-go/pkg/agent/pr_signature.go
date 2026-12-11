package agent

import (
	"fmt"
	"strings"
)

// SignatureAuthor is the line every signature has, whether or not it names an id.
const SignatureAuthor = "Authored by: Capri"

// SignatureIDLength is how many characters of an id the signature shows as its link text.
// It is for the eye only: the link itself carries the full id.
const SignatureIDLength = 5

// The rule for a signature that names an id, and the one for a signature that is the
// author line alone. The prompt asks for one of them, so it asks for nothing the signature
// does not have.
var (
	signatureOnlyRule = "The signature belongs on a pull request you open, and nowhere " +
		"else: don't add it to an issue, a comment, a commit message, a branch name or a " +
		"pull request you didn't open."
	signatureIDRule = "Keep the lines exactly as written: the label, the 5-character link " +
		"text, and the item's full id in the link. The links are `capri://` deep links that " +
		"open the item in the app. " + signatureOnlyRule
)

// SignatureID is the short form of a task's, run's or chat's id that the pull request
// signature shows.
func SignatureID(id string) string {
	if len(id) <= SignatureIDLength {
		return id
	}
	return id[:SignatureIDLength]
}

// TaskRunSignature is the pull request signature of a task run: the task it belongs to and
// the run itself, each linking to its page in Capri. Without ids it is SignatureAuthor
// alone.
func TaskRunSignature(taskID, runID string, ids bool) string {
	if !ids {
		return signature()
	}
	return signature(
		fmt.Sprintf("Task: [%s](capri://tasks/%s)", SignatureID(taskID), taskID),
		fmt.Sprintf("Run: [%s](capri://runs/%s)", SignatureID(runID), runID),
	)
}

// ChatSignature is the pull request signature of a chat, linking to the chat. Without ids
// it is SignatureAuthor alone.
func ChatSignature(chatID string, ids bool) string {
	if !ids {
		return signature()
	}
	return signature(fmt.Sprintf("Chat: [%s](capri://chats/%s)", SignatureID(chatID), chatID))
}

// signature fills the rule: who wrote the pull request, then the lines that name an id,
// then the rule that goes with them.
func signature(lines ...string) string {
	text := strings.Join(append([]string{SignatureAuthor}, lines...), "\n")
	rule := signatureOnlyRule
	if len(lines) > 0 {
		rule = signatureIDRule
	}
	return FillPrompt(PRSignaturePrompt, map[string]string{"signature": text, "rule": rule})
}
