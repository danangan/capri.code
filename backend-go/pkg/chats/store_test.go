package chats

import (
	"context"
	"path/filepath"
	"testing"
)

// A chat can name several repositories. Search matched only the first one
// (the `repo` column), so a chat was missing from its own repo's search
// results (danangan/capri.code#168).

func TestReadPathsRespectCanceledContext(t *testing.T) {
	store, err := NewChatStore(filepath.Join(t.TempDir(), "chats.db"))
	if err != nil {
		t.Fatal(err)
	}
	chatID, err := store.CreateChat("hello", []string{"acme/one"}, "main", "m")
	if err != nil {
		t.Fatal(err)
	}

	ctx, cancel := context.WithCancel(context.Background())
	cancel()

	if _, err := store.GetContext(ctx, chatID); err == nil {
		t.Fatal("GetContext: want error for canceled context")
	}
	if _, err := store.ListChats(ctx, 10, 0, "", nil, nil); err == nil {
		t.Fatal("ListChats: want error for canceled context")
	}
	if _, err := store.GetChat(ctx, chatID); err == nil {
		t.Fatal("GetChat: want error for canceled context")
	}
}
func TestListChatsSearchMatchesAnyConfiguredRepo(t *testing.T) {
	store, err := NewChatStore(filepath.Join(t.TempDir(), "chats.db"))
	if err != nil {
		t.Fatal(err)
	}
	first, second := "acme/one", "acme/two"
	if _, err := store.CreateChat("hello", []string{first, second}, "", "m"); err != nil {
		t.Fatal(err)
	}
	if _, err := store.CreateChat("other", []string{first}, "", "m"); err != nil {
		t.Fatal(err)
	}

	for _, search := range []string{"acme/one", "acme/two", "one", "two"} {
		page, err := store.ListChats(context.Background(), 20, 0, search, nil, nil)
		if err != nil {
			t.Fatalf("search %q: %v", search, err)
		}
		if search == "acme/one" || search == "one" {
			// both chats match first repo / "one" substring
			if page.Total != 2 {
				t.Errorf("search %q total = %d, want 2", search, page.Total)
			}
			continue
		}
		if page.Total != 1 || len(page.Items) != 1 || page.Items[0].Title != "hello" {
			t.Errorf("search %q = total=%d items=%+v, want the multi-repo chat only", search, page.Total, page.Items)
		}
	}
}

func TestListChatsSearchStillMatchesTitleAndFirstRepo(t *testing.T) {
	store, err := NewChatStore(filepath.Join(t.TempDir(), "chats.db"))
	if err != nil {
		t.Fatal(err)
	}
	if _, err := store.CreateChat("find-me", []string{"acme/first"}, "", "m"); err != nil {
		t.Fatal(err)
	}

	for _, search := range []string{"find-me", "acme/first", "first"} {
		page, err := store.ListChats(context.Background(), 20, 0, search, nil, nil)
		if err != nil {
			t.Fatalf("search %q: %v", search, err)
		}
		if page.Total != 1 {
			t.Errorf("search %q total = %d, want 1", search, page.Total)
		}
	}
}

func TestListChatsPreviewsTheLatestSuccessfulMessage(t *testing.T) {
	store, err := NewChatStore(filepath.Join(t.TempDir(), "chats.db"))
	if err != nil {
		t.Fatal(err)
	}
	chatID, err := store.CreateChat("hello", nil, "", "m")
	if err != nil {
		t.Fatal(err)
	}
	preview := func() *string {
		page, err := store.ListChats(context.Background(), 10, 0, "", nil, nil)
		if err != nil {
			t.Fatal(err)
		}
		return page.Items[0].Preview
	}
	if got := preview(); got != nil {
		t.Fatalf("no messages: preview = %q, want nil", *got)
	}
	if err := store.AddReply(chatID, "hello", "the answer", nil, nil); err != nil {
		t.Fatal(err)
	}
	if got := preview(); got == nil || *got != "the answer" {
		t.Fatalf("after a reply: preview = %v, want the answer", got)
	}
	if err := store.AddFailedReply(chatID, "again", "LLM down", nil, ReplyFailed); err != nil {
		t.Fatal(err)
	}
	if got := preview(); got == nil || *got != "again" {
		t.Fatalf("after a failed reply: preview = %v, want the user's message", got)
	}
}
