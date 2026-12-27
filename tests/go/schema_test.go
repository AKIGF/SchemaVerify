// SPDX-License-Identifier: MIT

// 以 santhosh-tekuri/jsonschema 检查每个用例，判断应与用例一致。运行方法见 tests/README.md。
package akigf

import (
	"maps"
	"os"
	"path/filepath"
	"testing"

	"github.com/santhosh-tekuri/jsonschema/v6"
)

const root = "../../"

func load(t *testing.T, path string) any {
	t.Helper()
	file, err := os.Open(path)
	if err != nil {
		t.Fatal(err)
	}
	defer file.Close()
	value, err := jsonschema.UnmarshalJSON(file)
	if err != nil {
		t.Fatal(err)
	}
	return value
}

func checker(t *testing.T, name string) *jsonschema.Schema {
	t.Helper()
	compiler := jsonschema.NewCompiler()
	if err := compiler.AddResource("akigf.json", load(t, root+"schema/akigf-v1.0.schema.json")); err != nil {
		t.Fatal(err)
	}
	if name == "Akigf" {
		return compiler.MustCompile("akigf.json")
	}
	return compiler.MustCompile("akigf.json#/$defs/" + name)
}

// 正文 4.5。结构合格后，按记录类型分别核对时间和已知的序列号。
func inOrder(list []any) bool {
	times, numbers := map[string]string{}, map[string]string{}
	for _, item := range list {
		event := item.(map[string]any)
		kind := event["record_type"].(string)
		gachaTs := event["gachaTs"].(string)
		if last, ok := times[kind]; ok && gachaTs > last {
			return false
		}
		times[kind] = gachaTs
		number := event["seqId"].(string)
		if number == "unknown" {
			continue
		}
		// 序列号没有前导零，位数相同时才逐位比较。
		last, ok := numbers[kind]
		if ok && (len(number) > len(last) || (len(number) == len(last) && number >= last)) {
			return false
		}
		numbers[kind] = number
	}
	return true
}

func TestCases(t *testing.T) {
	for _, item := range load(t, root+"fixtures/cases-v1.json").(map[string]any)["groups"].([]any) {
		group := item.(map[string]any)
		schema := checker(t, group["class"].(string))
		for _, item := range group["cases"].([]any) {
			testCase := item.(map[string]any)
			t.Run(group["class"].(string)+"："+testCase["name"].(string), func(t *testing.T) {
				value, whole := testCase["data"]
				if !whole {
					object := maps.Clone(group["base"].(map[string]any))
					if set, ok := testCase["set"].(map[string]any); ok {
						maps.Copy(object, set)
					}
					if remove, ok := testCase["remove"].([]any); ok {
						for _, key := range remove {
							delete(object, key.(string))
						}
					}
					value = object
				}
				expected, ok := testCase["schema_valid"]
				if !ok {
					expected = testCase["valid"]
				}
				err := schema.Validate(value)
				if (err == nil) != expected {
					t.Errorf("应为 %v，实际：%v", expected, err)
				}
				if group["class"] == "EndfieldAccount" && err == nil {
					if ordered := inOrder(value.(map[string]any)["list"].([]any)); ordered != testCase["valid"] {
						t.Errorf("记录次序应为 %v，实际：%v", testCase["valid"], ordered)
					}
				}
			})
		}
	}
}

func TestExamples(t *testing.T) {
	files, _ := filepath.Glob(root + "examples/*.json")
	if len(files) == 0 {
		t.Fatal("未找到示例文件")
	}
	for _, path := range files {
		if err := checker(t, "Akigf").Validate(load(t, path)); err != nil {
			t.Errorf("%s：%v", path, err)
		}
	}
}
