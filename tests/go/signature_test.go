// SPDX-License-Identifier: MIT

package akigf

import (
	"bytes"
	"crypto"
	"crypto/rsa"
	"crypto/sha256"
	"crypto/x509"
	"encoding/base64"
	"encoding/json"
	"os"
	"testing"

	"github.com/gowebpki/jcs"
)

// 以 Go 标准库和 gowebpki/jcs 验证签名示例，结论应与 Python 参考实现一致。
func TestSignature(t *testing.T) {
	var entry struct {
		Provider, Kid string
		PublicKey     string `json:"public_key"`
	}
	if err := json.Unmarshal(read(t, "keys/akigf-example.json"), &entry); err != nil {
		t.Fatal(err)
	}
	der := decode(t, entry.PublicKey)
	if digest := sha256.Sum256(der); base64.RawURLEncoding.EncodeToString(digest[:]) != entry.Kid {
		t.Error("公钥与指纹不符")
	}
	key, err := x509.ParsePKIXPublicKey(der)
	if err != nil {
		t.Fatal(err)
	}

	verify := func(raw []byte) error {
		var doc map[string]any
		decoder := json.NewDecoder(bytes.NewReader(raw))
		decoder.UseNumber() // 保留数字原有的写法
		if err := decoder.Decode(&doc); err != nil {
			t.Fatal(err)
		}
		signature := doc["signature"].(map[string]any)
		if signature["profile"] != "AKIGF-RSA-PSS-v1" {
			t.Error("签名方案有误")
		}
		if signature["kid"] != entry.Kid || signature["provider"] != entry.Provider {
			t.Error("公钥与文件中的提供方或指纹不符")
		}
		value := signature["value"].(string)
		delete(signature, "value")
		content, err := json.Marshal(doc)
		if err != nil {
			t.Fatal(err)
		}
		if content, err = jcs.Transform(content); err != nil {
			t.Fatal(err)
		}
		digest := sha256.Sum256(append([]byte("AKIGF-RSA-PSS-v1\n"), content...))
		return rsa.VerifyPSS(key.(*rsa.PublicKey), crypto.SHA256, digest[:], decode(t, value), &rsa.PSSOptions{SaltLength: 32})
	}

	raw := read(t, "akigf-v1.0-signed-example.json")
	if err := verify(raw); err != nil {
		t.Errorf("签名示例应当通过验证：%v", err)
	}
	if verify(bytes.Replace(raw, []byte(`"rarity": 5`), []byte(`"rarity": 4`), 1)) == nil {
		t.Error("改动之后不应通过验证")
	}
}

func read(t *testing.T, path string) []byte {
	t.Helper()
	raw, err := os.ReadFile(root + "examples/" + path)
	if err != nil {
		t.Fatal(err)
	}
	return raw
}

func decode(t *testing.T, text string) []byte {
	t.Helper()
	data, err := base64.RawURLEncoding.DecodeString(text)
	if err != nil {
		t.Fatal(err)
	}
	return data
}
