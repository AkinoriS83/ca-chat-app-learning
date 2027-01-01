# API のドキュメントを作る道具

## この資料で分かること

- サーバーのコードから、API のドキュメントを作る流れ
- Go のコードを読むための標準ライブラリ、`go/ast` と `go/types` の役割の違い
- 「この操作は、どの拒否を返しうるか」を、コードをたどって調べる方法
- 読めない書き方に出会ったとき、なぜ止まるのか

先に読む資料: [HTTP の API](../03-server/02-http-api.md)、[このコードを読むための Go](../03-server/01-go-language.md)

この資料は、ca-chat-app の本体から少し離れます。Go のコードを読むコードに興味がなければ、飛ばして構いません。

## 何を作るのか

API の説明を手で書くと、コードを変えたときに直し忘れます。`make api-doc` は、コードから Markdown を作ります。

```text
make api-doc                     # .api-doc/api.md に書き出す
make api-doc OUT=path/to/api.md  # 出力先を指定する
```

できたものから、一部を抜き出しました。

```text
### 送信

POST /api/messages

送信の要求を受ける(MSG-05)。

- ログイン: 要る
- 要るヘッダー: `X-Chat-Client`(値は、問わない)

| 状態コード | 符号 | 意味 |
| 400 | invalid_input   | 入力が正しくない。 |
| 401 | login_required  | ログインが要る。 |
| 404 | not_found       | 見つからない。 |
| 422 | body_too_long   | 本文が、長すぎる。 |
```

17の操作について、要求の形、応答の形、拒否の一覧が並びます。ハンドラーの[元のコード](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/httpapi/operations.go#L31-L53)には、401 や 422 という数は出てきません。`body_too_long` と決めているのはユースケースで、422 に直すのは別の関数です。離れた場所にあるものを、道具がつないでいます。

説明の文は、コードのコメントです。文を直したければ、コメントを直して作り直します。写しで `sendMessage` のコメントを書き換えると、出力は、その1行だけが変わりました(2027-01-02)。

## コードを読む、2つの段階

プログラムにとって、ソースコードはただの文字の並びです。意味を取り出すには、段階を踏みます。

```mermaid
flowchart LR
  A["ソースコード<br>文字の並び"] -->|"go/parser"| B["構文木<br>go/ast"]
  B -->|"go/types"| C["型と名前の情報"]
  B --> D["extract.go<br>調べる"]
  C --> D
  D --> E["render.go<br>Markdown にする"]
```

| ライブラリ | 分かること | 分からないこと |
|---|---|---|
| `go/ast` | 「ここに関数の呼び出しがある」「ここに `case` がある」という**形** | `h` が何の型か、`Handle` がどこで定義されたか |
| `go/types` | 名前が**何を指すか**、式の型、定数の値 | — |

たとえば `mux.Handle("POST /api/messages", …)` という行を考えます。構文木だけで分かるのは、「何かの `Handle` を、2つの引数で呼んでいる」ことです。それが `net/http` の `ServeMux` の `Handle` なのか、偶然同じ名前の別のものなのかは、型の情報で見分けます。

文字の検索(`grep`)で済ませない理由も、ここにあります。変数の名前が変わっても、別の行に分けて書かれても、同じものだと分かります(解釈)。

どちらも標準ライブラリです。この道具は、外部の依存物を1つも使っていません([go.mod](../../../../ca-chat-app/blob/v0.1.0/tools/apidoc/go.mod))。

### 読み込む

[tools/apidoc/load.go の load の前半](../../../../ca-chat-app/blob/v0.1.0/tools/apidoc/load.go#L79-L103)

```go
// load は、dir のパッケージを、ソースコードから読む。テストのファイルは、読まない。
func (l *loader) load(dir string) (*source, error) {
	path := l.module + "/" + dir
	src := &source{
		info: &types.Info{
			Defs:       map[*ast.Ident]types.Object{},
			Uses:       map[*ast.Ident]types.Object{},
			Types:      map[ast.Expr]types.TypeAndValue{},
			Selections: map[*ast.SelectorExpr]*types.Selection{},
		},
		funcs: map[*types.Func]*ast.FuncDecl{},
	}
	// GoFiles は、名前の順に並んでいる。
	for _, name := range l.pkgs[path].GoFiles {
		file, err := parser.ParseFile(l.fset, filepath.Join(l.root, dir, name), nil, parser.ParseComments)
		if err != nil {
			return nil, err
		}
		src.files = append(src.files, file)
	}
	pkg, err := (&types.Config{Importer: l.imp}).Check(path, l.fset, src.files, src.info)
	if err != nil {
		return nil, err
	}
	src.types = pkg
```

`types.Config` の `Check` が、型を調べて `types.Info` の表を埋めます。**用意した表だけ**が埋まる決まりなので、使うものを先に作っています([go/types の Info](https://pkg.go.dev/go/types#Info)。2027-01-02 に確認)。

| 表 | 引けること |
|---|---|
| `Defs` | この名前が、ここで**定義している**もの |
| `Uses` | この名前が、**指している**もの |
| `Types` | この式の型。定数なら、その値も |
| `Selections` | `h.cfg` のような式が、どの項目やメソッドを選んでいるか |

型を調べるには、`import` している相手の型も要ります。この道具は、`go list -export` に、コンパイルした結果のファイルの場所を尋ねて、そこから読みます。そのため、サーバーがコンパイルできない状態では、ドキュメントも作れません。

## 経路から、ハンドラーを見つける

[tools/apidoc/extract.go の routes の一部](../../../../ca-chat-app/blob/v0.1.0/tools/apidoc/extract.go#L138-L160)

```go
		ast.Inspect(file, func(n ast.Node) bool {
			call, ok := n.(*ast.CallExpr)
			if !ok {
				return true
			}
			callee := calleeOf(x.api, call)
			if callee == nil || callee.Pkg() == nil || callee.Pkg().Path() != "net/http" {
				return true
			}
			isMux := callee.Signature().Recv() != nil && strings.HasSuffix(callee.Signature().Recv().Type().String(), "http.ServeMux")
			if !isMux && callee.Name() != "Handle" && callee.Name() != "HandleFunc" {
				return true
			}
			if isMux && callee.Name() == "ServeHTTP" {
				return true
			}
			if !isMux || callee.Name() != "Handle" || call.Pos() < newFunc.Pos() || call.End() > newFunc.End() {
				x.stop(call.Pos(), "経路の登録は、New の中の、ServeMux の Handle だけに対応している")
			}
			pattern := x.stringConstant(call.Args[0])
			if pattern == "/" {
				// 端末の配布物。API ではない。
				return true
```

`ast.Inspect` は、木のすべての節を順に訪ねます。関数の呼び出し(`*ast.CallExpr`)のうち、`net/http` のものだけを取り出し、1つ目の引数から `"POST /api/messages"` を読みます。

`x.stringConstant` は、文字が直接書いてあるかではなく、**定数かどうか**を見ます。`const path = "…"` と分けて書かれていても、`types.Info` から値が引けます。

2つ目の引数は、`h.api(h.sendMessage)` の形です。外側の `h.api` は[固定のヘッダーなどを確かめる関数](../04-security/03-cross-origin-defense.md)、内側がハンドラーです。分けて取り出すので、「要るヘッダー」も分かります。

## 拒否を、たどって集める

この道具の中心です。「送信」がどの拒否を返しうるかは、1つの関数を見ても分かりません。

```mermaid
flowchart TD
  H["httpapi の sendMessage"] -->|"呼ぶ"| R["readSendMessage<br>ReasonUnreadable"]
  H -->|"cfg.SendMessage は<br>inport のインターフェイス"| I{"実装している型は"}
  I -->|"types.Implements"| E["usecase の<br>SendMessage.Execute"]
  E -->|"呼ぶ"| A["authenticate<br>ReasonLoginRequired"]
  E -->|"呼ぶ"| B["bodyReason<br>ReasonBodyTooLong など"]
```

### 届く関数を、すべて訪ねる

[tools/apidoc/load.go の reach](../../../../ca-chat-app/blob/v0.1.0/tools/apidoc/load.go#L121-L146)

```go
// reach は、fn と、fn から、同じパッケージの中で届く関数の、本体の節を、visit に渡す。
// 名前が現れる関数を、すべて、届くものとして扱う(呼び出しと、関数の値としての受け渡しを、分けない)。
func (s *source) reach(fn *types.Func, visit func(ast.Node)) {
	seen := map[*types.Func]bool{}
	var walk func(*types.Func)
	walk = func(fn *types.Func) {
		decl := s.funcs[fn.Origin()]
		if decl == nil || seen[fn.Origin()] {
			return
		}
		seen[fn.Origin()] = true
		ast.Inspect(decl.Body, func(n ast.Node) bool {
			if n == nil {
				return true
			}
			visit(n)
			if id, ok := n.(*ast.Ident); ok {
				if callee, ok := s.info.Uses[id].(*types.Func); ok {
					walk(callee)
				}
			}
			return true
		})
	}
	walk(fn)
}
```

ある関数の本体を調べ、中に別の関数の名前があれば、そこへも進みます。`seen` は、1度訪ねた関数を覚えておく印です。互いに呼び合う関数があっても、止まらなくなることはありません。

呼んでいるかどうかは見ずに、**名前が現れたら届く**とみなします。関数を値として渡す書き方も、漏らさずに拾うためです。その代わり、実際には起こらない拒否まで載る可能性があります。足りないより、多い側に倒しています(解釈)。

### インターフェイスの向こうへ渡る

ハンドラーが知っているのは、`inport.SendMessage` というインターフェイスだけです。層の分け方のために、`httpapi` のコードのどこにも `usecase` の名前はありません。たどる道が、ここで途切れます。

[tools/apidoc/extract.go の implementation](../../../../ca-chat-app/blob/v0.1.0/tools/apidoc/extract.go#L486-L507)

```go
// implementation は、port を実装する、ユースケースの Execute を返す。
func (x *extractor) implementation(port types.Type, pos token.Pos) *types.Func {
	var found []*types.Func
	scope := x.usecase.types.Scope()
	for _, name := range scope.Names() {
		obj, ok := scope.Lookup(name).(*types.TypeName)
		if !ok {
			continue
		}
		ptr := types.NewPointer(obj.Type())
		if !types.Implements(ptr, port.Underlying().(*types.Interface)) {
			continue
		}
		if m, _, _ := types.LookupFieldOrMethod(ptr, true, x.usecase.types, "Execute"); m != nil {
			found = append(found, m.(*types.Func))
		}
	}
	if len(found) != 1 {
		x.stop(pos, "%s を実装するユースケースが、1つでない(%d)", types.TypeString(port, types.RelativeTo(x.inport.types)), len(found))
	}
	return found[0]
}
```

そこで、`usecase` のすべての型について、「このインターフェイスを満たすか」を尋ねます。Go に `implements` の宣言はないので、コンパイラーと同じ判定を、`types.Implements` にさせるわけです。

見つかった数が1でなければ、止まります。入力ポートのメソッドには[必ず専用の型が含まれる](../02-clean-architecture/04-ports.md#空の入力にも型がある)ので、別のユースケースと取り違えることはありません。層の決まりが、道具の前提にもなっています。

### 理由を、状態コードに直す

集めた `inport.ReasonBodyTooLong` を `422 body_too_long` に直す対応は、`httpapi` の `rejectionResponse` にあります。道具は、この `switch` の `case` と `return` を読み取って、表にします。

[httpapi/response.go の rejectionResponse の一部](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/httpapi/response.go#L147-L154)

```go
	case inport.ReasonBodyInvalidChar:
		return http.StatusUnprocessableEntity, codeBodyInvalidChar, true
	case inport.ReasonBodyTooLong:
		return http.StatusUnprocessableEntity, codeBodyTooLong, true
	case inport.ReasonBodyEmpty:
		return http.StatusUnprocessableEntity, codeBodyEmpty, true
	case inport.ReasonInvalidInput:
		return http.StatusBadRequest, codeInvalidInput, true
```

同じ対応を、道具の中に書き写してはいません。写せば、どちらかを直し忘れます。

## 読めないものに出会ったら、止まる

Go の書き方は自由です。この道具が対応しているのは、ca-chat-app が実際に使っている書き方だけです。写しで、経路の登録を1つだけ `HandleFunc` に替えてみました。

```text
apidoc: internal/adapter/httpapi/handler.go:80: 経路の登録は、New の中の、ServeMux の Handle だけに対応している
exit status 1
```

その操作を飛ばして続けることもできたはずです。しかし、それでは**1つ足りないドキュメント**ができ、読む人には足りないことが分かりません。だから、場所を示して止まります。

取りこぼしの確認も、自分で行います。

[tools/apidoc/extract.go の checkReached](../../../../ca-chat-app/blob/v0.1.0/tools/apidoc/extract.go#L509-L520)

```go
// checkReached は、ユースケースの中で使われる、拒否の理由が、どれも、いずれかの操作から届いたことを確かめる。
// 届かないものがあれば、辿り方が足りず、ドキュメントから、符号が欠けている恐れがある。
func (x *extractor) checkReached() {
	for _, file := range x.usecase.files {
		ast.Inspect(file, func(n ast.Node) bool {
			if id := x.reasonAt(x.usecase, x.usecaseCompared, n); id != nil && !x.reached[id] {
				x.stop(id.Pos(), "どの操作からも届かない、拒否の理由である: %s", id.Name)
			}
			return true
		})
	}
}
```

ユースケースにある拒否の理由のうち、どの操作からもたどり着けないものがあれば、たどり方が足りないとみなして失敗します。

止めるときには `panic` を使い、入口の `extract` で受けて、ふつうのエラーに直しています。深い所で見つけた問題を、途中の関数すべてに戻り値として持たせずに済みます。サーバーのコードでは、この書き方をしていません。1つの入口から始まり、失敗したら全体をやめる道具だから使える形です(解釈)。

## いつも、同じ結果にする

同じコードからは、同じ出力ができます。作った日付や、コミットの識別子は書きません。違いが出たら、それはコードの違いです。

Go の `map` は、取り出す順が決まっていません。そのため、`map` に集めたものは、並べ替えてから書き出します。

[tools/apidoc/extract.go の document の末尾](../../../../ca-chat-app/blob/v0.1.0/tools/apidoc/extract.go#L120-L129)

```go
	for f := range x.used {
		doc.failures = append(doc.failures, f)
	}
	sortFailures(doc.failures)
	for _, t := range x.named {
		doc.types = append(doc.types, t)
	}
	slices.SortFunc(doc.types, func(a, b structType) int { return cmp.Compare(a.name, b.name) })
	return doc
}
```

写しで2回作って比べると、1文字も違いませんでした(2027-01-02)。

### 手で書いたファイルを、消さない

[Makefile の api-doc](../../../../ca-chat-app/blob/v0.1.0/Makefile#L79-L86)

```make
OUT := .api-doc/api.md
api-doc:
	@if [ -e '$(OUT)' ] && [ "$$(head -n 1 '$(OUT)')" != '<!-- make api-doc が作った -->' ]; then \
		echo 'make api-doc が作ったファイルではないため、上書きしない: $(OUT)' >&2; exit 1; fi
	@mkdir -p .api-doc '$(dir $(OUT))'
	@$(ONCE) -T api-doc > .api-doc/new.md
	@cp .api-doc/new.md '$(OUT)'
	@echo '書き出した: $(OUT)'
```

守りが2つあります。

- **上書きの確認**: 出力の最初の行には `<!-- make api-doc が作った -->` と書かれます。既にあるファイルの1行目が違えば、手で書いたものとみなして止まります。
- **途中の結果を、別に置く**: いったん `new.md` に書き、成功したときだけ写します。`> api.md` と直接書くと、失敗したときに、前のファイルが空になります。

## 道具も、テストする

テストは、小さな[見本のサーバー](../../../../ca-chat-app/tree/v0.1.0/tools/apidoc/testdata/server)を読ませます。

- **出力の全体を、[want.md](../../../../ca-chat-app/blob/v0.1.0/tools/apidoc/testdata/want.md) と比べる。** 置き場所を変えても、くり返しても同じになることも確かめます。
- **見本を1か所だけ書き換え、止まることを確かめる。** 10通りあります。

[tools/apidoc/apidoc_test.go の、止まることの確認の一部](../../../../ca-chat-app/blob/v0.1.0/tools/apidoc/apidoc_test.go#L43-L52)

```go
	tests := map[string]struct{ file, old, new, want string }{
		"HandleFunc による登録": {
			api, `mux.Handle("GET /api/names", h.api(h.search))`, `mux.HandleFunc("GET /api/names", h.search)`, "ServeMux の Handle だけ",
		},
		"New の外での登録": {
			api, "func (h *Handler) unknownPath(", "func other(m *http.ServeMux, h http.Handler) { m.Handle(\"GET /api/x\", h) }\n\nfunc (h *Handler) unknownPath(", "New の中の",
		},
		"確認を通さない経路": {
			api, "h.api(h.search)", "http.HandlerFunc(h.search)", "h.確認(h.ハンドラー)",
		},
```

本物のサーバーを読ませないのは、API を1つ足すたびに、道具のテストまで直すことになるからです(解釈)。

このテストは、`make check` には入っていません。道具を直したときに、自分で動かします。

```text
docker compose --profile check run --rm api-doc go test ./...
```

## なぜこうしたか

この道具を選んだ理由を書いた ADR は、ありません。[README](../../../../ca-chat-app/blob/v0.1.0/README.md)「Web API のドキュメントを作る」と、コードのコメントから分かることを挙げます。

- **できたものは、リポジトリに入れない。** `.api-doc/` は Git の対象外です。要るときに作ります。
- **正しいのは、仕様とコード。** ドキュメントは、その写しです。
- **型から分からないことは、書かない。** 「2,000文字まで」のような条件は、仕様を見るように案内します。

一般には、OpenAPI のような形式で API を定義し、そこからドキュメントやコードを作る方法もよく使われます。先に定義を書くか、コードから取り出すかの違いです。ca-chat-app のやり方は、この API の書き方にしか使えない代わりに、コードのほかに書き足すものがありません(解釈)。

## つまずきやすい点

- **ハンドラーを足した後に、`make api-doc` が失敗することがある。** `make check` は通るので、気付くのは次に作るときです。道具を直すか、ハンドラーの書き方をそろえます。
- **`tools/apidoc` は、`server/` とは別のモジュール。** サーバーのコードを `import` してはいません。ファイルとして読んでいます。だから、`internal/` の中も読めます。
- **載っている拒否が、いつも起こるとは限らない。** コードの上で届くものを、すべて挙げたものです。
- **コメントの書き方が、出力に現れる。** 載るのは最初の段落だけで、先頭の「名前 は、」は除かれます。

## 次に読む資料

品質と道具の資料は、ここまでです。文書と AI を使った開発の進め方は、[文書と、機能の切り分け](../07-development-process/01-documents-and-slices.md)から扱います。
