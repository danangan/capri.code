package router

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"path/filepath"
	"testing"

	"github.com/danangan/capri/backend-go/pkg/chats"
	"github.com/gin-gonic/gin"
)

func newChatsRouter(t *testing.T) (*gin.Engine, *chats.ChatStore) {
	t.Helper()
	store, err := chats.NewChatStore(filepath.Join(t.TempDir(), "chats.db"))
	if err != nil {
		t.Fatal(err)
	}
	service := chats.NewChatService(store, nil, nil, nil, nil, nil, nil, nil, false)
	t.Cleanup(service.Close)
	return serve(func(r gin.IRoutes) { AddChatRoutes(r, service) }), store
}

func TestPatchChatModelRejectsEmptyOrWhitespace(t *testing.T) {
	router, store := newChatsRouter(t)
	chatID, err := store.CreateChat("hello", nil, "main", "openai/gpt-5")
	if err != nil {
		t.Fatal(err)
	}

	for _, path := range []string{
		"/chats/" + chatID + "/model?model=",
		"/chats/" + chatID + "/model",
		"/chats/" + chatID + "/model?model=%20%20%20",
	} {
		rec := httptest.NewRecorder()
		router.ServeHTTP(rec, httptest.NewRequest(http.MethodPatch, path, nil))
		if rec.Code != http.StatusUnprocessableEntity {
			t.Fatalf("%s: status = %d, body = %s", path, rec.Code, rec.Body.String())
		}

		var body map[string]any
		if err := json.Unmarshal(rec.Body.Bytes(), &body); err != nil {
			t.Fatalf("%s: unmarshal: %v", path, err)
		}
		detail, ok := body["detail"].([]any)
		if !ok || len(detail) != 1 {
			t.Fatalf("%s: detail = %#v", path, body["detail"])
		}
		msg, _ := detail[0].(map[string]any)["msg"].(string)
		if msg != "model must not be empty" {
			t.Fatalf("%s: msg = %q", path, msg)
		}

		chat, err := store.GetChat(context.Background(), chatID)
		if err != nil {
			t.Fatal(err)
		}
		if chat.Model != "openai/gpt-5" {
			t.Fatalf("%s: model changed to %q", path, chat.Model)
		}
	}
}

func TestPatchChatModelUpdatesValidModel(t *testing.T) {
	router, store := newChatsRouter(t)
	chatID, err := store.CreateChat("hello", nil, "main", "openai/gpt-5")
	if err != nil {
		t.Fatal(err)
	}

	rec := httptest.NewRecorder()
	router.ServeHTTP(rec, httptest.NewRequest(http.MethodPatch, "/chats/"+chatID+"/model?model=openai%2Fgpt-5-mini", nil))
	if rec.Code != http.StatusOK {
		t.Fatalf("status = %d, body = %s", rec.Code, rec.Body.String())
	}

	var body map[string]any
	if err := json.Unmarshal(rec.Body.Bytes(), &body); err != nil {
		t.Fatal(err)
	}
	if body["model"] != "openai/gpt-5-mini" {
		t.Fatalf("model = %#v", body["model"])
	}

	chat, err := store.GetChat(context.Background(), chatID)
	if err != nil {
		t.Fatal(err)
	}
	if chat.Model != "openai/gpt-5-mini" {
		t.Fatalf("stored model = %q", chat.Model)
	}
}

func TestPatchChatModelNotFound(t *testing.T) {
	router, _ := newChatsRouter(t)

	rec := httptest.NewRecorder()
	router.ServeHTTP(rec, httptest.NewRequest(http.MethodPatch, "/chats/missing/model?model=openai%2Fgpt-5-mini", nil))
	if rec.Code != http.StatusNotFound {
		t.Fatalf("status = %d, body = %s", rec.Code, rec.Body.String())
	}
}
