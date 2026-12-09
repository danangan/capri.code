package security

import (
	"crypto/aes"
	"crypto/cipher"
	"crypto/hmac"
	"crypto/rand"
	"crypto/sha256"
	"encoding/base64"
	"errors"
	"fmt"
	"os"
	"strings"
)

const (
	KeyBytes = 32
)

var ErrDecryption = errors.New("could not decrypt")

// SecretCipher mirrors encryption.SecretCipher. It encrypts secrets with a key
// derived from the key file and the salt in the database. The salt isn't secret, so
// only the key file keeps the secrets safe.
type SecretCipher struct {
	key []byte
}

func NewSecretCipher(key, salt []byte) *SecretCipher {
	return &SecretCipher{key: hkdf(key, salt, []byte("user_config"))}
}

func (c *SecretCipher) Encrypt(value string) (string, error) {
	block, err := aes.NewCipher(c.key)
	if err != nil {
		return "", err
	}
	gcm, err := cipher.NewGCM(block)
	if err != nil {
		return "", err
	}
	nonce := make([]byte, gcm.NonceSize())
	if _, err := rand.Read(nonce); err != nil {
		return "", err
	}
	sealed := gcm.Seal(nonce, nonce, []byte(value), nil)
	return "gcm:v1:" + base64.RawURLEncoding.EncodeToString(sealed), nil
}

func (c *SecretCipher) Decrypt(token string) (string, error) {
	encoded, ok := strings.CutPrefix(token, "gcm:v1:")
	if !ok {
		return "", ErrDecryption
	}
	sealed, err := base64.RawURLEncoding.DecodeString(encoded)
	if err != nil {
		return "", ErrDecryption
	}
	block, err := aes.NewCipher(c.key)
	if err != nil {
		return "", ErrDecryption
	}
	gcm, err := cipher.NewGCM(block)
	if err != nil || len(sealed) < gcm.NonceSize() {
		return "", ErrDecryption
	}
	plain, err := gcm.Open(nil, sealed[:gcm.NonceSize()], sealed[gcm.NonceSize():], nil)
	if err != nil {
		return "", ErrDecryption
	}
	return string(plain), nil
}

// DatabaseKey is SQLCipher's raw key, from the key file next to the database. A raw
// key skips SQLCipher's key derivation, which would otherwise run on every
// connection.
func DatabaseKey(databasePath string) (string, error) {
	key, err := LoadOrCreateKey(strings.TrimSuffix(databasePath, ".db") + ".key")
	if err != nil {
		return "", err
	}
	derived := hkdf(key, nil, []byte("database"))
	return fmt.Sprintf("x'%x'", derived), nil
}

func LoadOrCreateKey(path string) ([]byte, error) {
	if data, err := os.ReadFile(path); err == nil {
		if len(data) != KeyBytes {
			return nil, fmt.Errorf("%s is damaged: expected %d bytes", path, KeyBytes)
		}
		return data, nil
	}
	key := make([]byte, KeyBytes)
	if _, err := rand.Read(key); err != nil {
		return nil, err
	}
	if err := CreatePrivateFile(path, key); err != nil {
		return nil, err
	}
	return os.ReadFile(path)
}

func RandomHex(n int) string {
	data := make([]byte, n)
	if _, err := rand.Read(data); err != nil {
		panic(err)
	}
	return fmt.Sprintf("%x", data)
}

// hkdf is HKDF-SHA256 with a 32-byte output.
func hkdf(input, salt, info []byte) []byte {
	if salt == nil {
		salt = make([]byte, sha256.Size)
	}
	extract := hmac.New(sha256.New, salt)
	extract.Write(input)
	prk := extract.Sum(nil)
	expand := hmac.New(sha256.New, prk)
	expand.Write(info)
	expand.Write([]byte{1})
	return expand.Sum(nil)[:KeyBytes]
}
