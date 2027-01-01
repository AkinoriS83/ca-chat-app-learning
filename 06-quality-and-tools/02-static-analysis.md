# 静的な検査

## この資料で分かること

- プログラムを動かさずに、何を見つけられるか
- サーバー、クライアント、リポジトリの全体に当てる検査の一覧
- 秘密の検出(gitleaks)と、配布物の検査が、見つけるものと見逃すもの
- ロックファイルが、何を固定しているか

先に読む資料: [構造を検査で守る](../02-clean-architecture/11-enforcing-structure.md)

## 動かさずに、見つける

テストは、プログラムを動かして結果を見ます。静的な検査は、コードを**読むだけ**で誤りを見つけます。テストが通らない道も対象になり、準備も要りません。その代わり、「2,000文字まで」という決まりが正しく守られているか、といった意味のことは分かりません。

`make check` が行う検査を、読むもので分けます。

| 読むもの | 道具 | 見つけるもの | ターゲット |
|---|---|---|---|
| リポジトリの履歴とファイル | gitleaks | 秘密らしい文字列 | `secrets` |
| ロックファイル | `test -s` | 消えていること | `lockfiles` |
| Go のコード | gofmt | 書式のずれ | `server-lint` |
| Go のコード | golangci-lint | 誤りになりやすい書き方、標準ライブラリの制限 | `server-lint` |
| Go の `import` と、渡す値の型 | go-arch-lint | 層の決まりへの違反 | `server-lint` |
| TypeScript と Svelte | svelte-check | 型の食い違い | `client-lint` |
| TypeScript と Svelte | ESLint | 禁じた書き方、`import` の向き | `client-lint` |
| ビルドした配布物 | シェルスクリプト | 外部の出所への参照 | `external-refs` |

次の3つは、ほかの資料で詳しく扱いました。

- go-arch-lint と depguard: [構造を検査で守る](../02-clean-architecture/11-enforcing-structure.md#go-arch-lint-パッケージの間の依存)
- svelte-check と、型の設定: [Svelte、TypeScript、Vite](../05-client/01-svelte-typescript-vite.md#typescript-の設定を読む)
- ESLint の `import` の向き: [クライアントの分け方](../05-client/02-client-structure.md#向きを検査で守る)

## サーバー

### gofmt: 書式を、話し合わない

`gofmt` は、Go に付いてくる整形の道具です。字下げや空白の置き方が1通りに決まるので、好みを議論する余地がありません。

`gofmt -l` は、整っていないファイルの名前を表示しますが、**見つけても成功で終わります**。そこで `Makefile` は、出力が空かどうかを見て、空でなければ失敗にします。

クライアントには、書式をそろえる道具を入れていません。書式の揺れがレビューの妨げになった時点で加える、と決めています([ADR-0006](../../../../ca-chat-app/blob/v0.1.0/docs/adr/0006-check-and-test-tools.md)「検討した代替案」)。

### golangci-lint: 検査をまとめて動かす

golangci-lint は、多くの検査をまとめて動かす道具です。1つずつの検査を linter と呼びます。

[server/.golangci.yml の、使う検査](../../../../ca-chat-app/blob/v0.1.0/server/.golangci.yml#L4-L9)

```yaml
linters:
  default: standard
  enable:
    # 構造の検査(go-arch-lint)が書けない、標準ライブラリの制限を補う(ADR-0006)。
    # 層を加える・変えるときは、.go-arch-lint.yml と、両方を直す。
    - depguard
```

`standard` は、道具が選んだ既定の組です。v2.16.0 では5つでした。それぞれが当たる誤りを1つのファイルに書き、写しで動かしました(2027-01-02)。

<!-- 引用ではない -->
```go
// 説明のために書いた例です。
func unusedHelper() int { return 1 }

func Bad(name string) string {
	os.Remove(name)
	n := 1
	n = 2
	fmt.Printf("%d\n", name)
	if strings.Index(name, "a") != -1 {
		return ""
	}
	return fmt.Sprint(n)
}
```

| 検査 | 表示 | 何が問題か |
|---|---|---|
| errcheck | Error return value of `os.Remove` is not checked | エラーを捨てている |
| govet | fmt.Printf format %d has arg name of wrong type string | 書式と値の型が合わない |
| ineffassign | ineffectual assignment to n | 入れた値を、使う前に上書きしている |
| staticcheck | should use strings.Contains(name, "a") instead | 意味のはっきりした書き方がある |
| unused | func unusedHelper is unused | 使われていない |

どれもコンパイルは通ります。中でも errcheck は、Go では特に役に立ちます。Go のエラーは戻り値なので、受け取らなければ、失敗したことに誰も気付けません(解釈)。

わざと捨てるときは、`_ = s.Close()` と書きます。「忘れた」のではなく「要らないと判断した」ことが、読む人にも伝わります。

ca-chat-app が足しているのは、depguard の1つだけです。golangci-lint には、ほかにも多くの検査があります。増やすほど、直す必要のない指摘も増えます(解釈)。

## クライアント: 禁じる書き方を、自分で決める

ESLint は、規則を組み合わせて使います。ca-chat-app は、推奨の組を3つ土台にし、自分の規則を重ねています。

[client/eslint.config.js の、土台](../../../../ca-chat-app/blob/v0.1.0/client/eslint.config.js#L22-L26)

```js
export default ts.config(
  { ignores: ['dist/', 'node_modules/'] },
  js.configs.recommended,
  ...ts.configs.recommended,
  ...svelte.configs.recommended,
```

`innerHTML` を禁じる規則は[XSS の資料](../04-security/05-rate-limit-and-information-leak.md#抜け道を検査で塞ぐ)で見ました。それだけでは止められない書き方を、次の規則が補います。

[client/eslint.config.js の no-restricted-syntax](../../../../ca-chat-app/blob/v0.1.0/client/eslint.config.js#L50-L67)

```js
      'no-restricted-syntax': [
        'error',
        // Svelte の、要素の中身を、値と結び付ける書き方(bind:innerHTML)。
        {
          selector: "SvelteDirective[kind='Binding'][key.name.name=/^(innerHTML|outerHTML)$/]",
          message: restrictedHTML,
        },
        // 名前を、項目として渡す書き方(Object.assign(要素, { innerHTML: 値 }) など)。
        {
          selector: "Property[key.name=/^(innerHTML|outerHTML)$/], Property[key.value=/^(innerHTML|outerHTML)$/]",
          message: restrictedHTML,
        },
        // 実行時に、行き先を決める import。import の向きの検査(下の規則)が、止められないためである。
        {
          selector: 'ImportExpression',
          message: 'import() は、使わない。import の向きの検査が、止められない(ADR-0002)。',
        },
      ],
```

`no-restricted-syntax` は、**コードの形**を指定して禁じます。ESLint は、コードを文字ではなく木の形(構文木)に直して調べます。`selector` は、その木の中の探し方で、CSS のセレクターに似ています。

- 1つ目は、Svelte の `bind:innerHTML={…}` です。代入の文がないので、`innerHTML` という項目の参照としては現れません。
- 2つ目は、`Object.assign(el, { innerHTML: … })` です。名前が、渡す値の側に書かれます。
- 3つ目は、`import()` です。[向きの検査をすり抜ける](../05-client/02-client-structure.md#向きを検査で守る)ためです。

### すり抜けるものも、試す

写しに部品を1つ置き、いろいろな書き方を試しました(2027-01-02)。

| 書き方 | 結果 |
|---|---|
| `el.innerHTML = text` | 止める |
| `el['innerHTML'] = text` | 止める |
| `Object.assign(el, { innerHTML: text })` | 止める |
| `<div bind:innerHTML={html}>` | 止める |
| `{@html text}` | 止める |
| `const key = 'inner' + 'HTML'` と組み立て、`el[key] = text` | **通る** |
| `<a href={text}>` | **通る** |

下の2つは、値が決まるのが実行時なので、読むだけでは分かりません。[ADR-0002](../../../../ca-chat-app/blob/v0.1.0/docs/adr/0002-client-implementation.md)「帰結」は、この2つを、レビューで確かめるものとして挙げています。**止められないものを知っておくこと**が、検査を使う側の仕事です(解釈)。

### 警告を、残さない

`package.json` の命令には、`eslint --max-warnings 0` と `svelte-check --fail-on-warnings` とあります。警告が1件でもあれば失敗です。

「警告は後で直す」とすると、数が増えて誰も読まなくなります(解釈)。直すか、規則を外すか、どちらかを選ばせる設定です。

検査をその場で止める注記(`//nolint` や `eslint-disable`)を書くときは、理由を添える決まりです(ADR-0006「決定」)。`v0.1.0` のコードには、1つもありません。

## gitleaks: 秘密を、リポジトリに入れない

ca-chat-app のリポジトリは公開です。パスワードや鍵を1度でもコミットすると、後から消しても履歴に残ります。

[Makefile の secrets](../../../../ca-chat-app/blob/v0.1.0/Makefile#L25-L28)

```make
# 秘密を含めないことの確認(CMN-05)。リポジトリの履歴と、作業中のファイルを検査する。
secrets:
	$(ONCE) gitleaks git --no-banner --redact .
	$(ONCE) gitleaks dir --no-banner --redact .
```

2回動かすのは、見る場所が違うためです。

| 命令 | 見るもの |
|---|---|
| `gitleaks git` | コミットの履歴。`git log -p` が示す変更を読む |
| `gitleaks dir` | 今あるファイル。まだコミットしていないものも含む |

出所は [gitleaks の README](https://github.com/gitleaks/gitleaks/blob/v8.30.1/README.md)です(2027-01-02 に確認)。`--redact` は、見つけた秘密を伏せて表示します。検査の記録から漏れては、意味がありません。

乱数から作った偽の鍵で試しました。コミットした後、次のコミットで消した場合です(2027-01-02)。

```text
== gitleaks git
Finding:     apiKey = "REDACTED"
RuleID:      generic-api-key
File:        config.ts
WRN leaks found: 1

== gitleaks dir
INF no leaks found
```

ファイルを見ても、もうありません。履歴には残っています。見つかったら、履歴から消すより先に、**その秘密を使えなくする**のが基本です(解釈)。公開した時点で、誰かが写している可能性があるためです。

### 見つからない秘密もある

gitleaks は、秘密らしい形を探します。同じ日に、ほかの書き方も試しました。

| 書いたもの(値は乱数から作った64文字) | 結果 |
|---|---|
| `POSTGRES_PASSWORD: <値>` | 見つける |
| `postgres://chat:<値>@db:5432/chat` | **見つけない** |
| `<値>` だけのファイル | **見つけない** |
| `const password = "hunter2"` | **見つけない**。短く、でたらめさが足りないためと見られる(解釈) |

「検査が通ったから、秘密はない」とは言えません。ca-chat-app は、検査の前に、**秘密が入りにくい置き方**をしています。パスワードは、リポジトリの外のファイルに置きます([Docker と Compose](03-docker-and-compose.md#秘密はファイルで渡す))。無視の指定を誤っても、コミットには入りません。

## 配布物が、外を指していないこと

画面のプログラムは、すべて自分のサーバーから配ります。外部の配信元から読み込むと、配信元が乗っ取られたときに、画面の中身を替えられてしまいます。そこで、ビルドした**結果**を調べます。

[scripts/check-external-refs.sh の、拾う所](../../../../ca-chat-app/blob/v0.1.0/scripts/check-external-refs.sh#L35-L39)

```sh
# 1行に、「ファイル:指定」の形で、拾う。配布物のファイルの名前は、「:」を含まない。
{
  grep -rIoE "(https?|wss?)://[$chars]*" "$dist" || true
  grep -rIoE "[\"'\`=(]//[A-Za-z0-9][$chars]*" "$dist" | sed -E "s/:[\"'\`=(]\/\//:\/\//" || true
} | sort -u >"$found"
```

`http://` などで始まるものと、引用符などの直後の `//` で始まるものを拾います。`//cdn.example.com/x.js` のように、スキームを省いた書き方があるためです。

拾ったものは、許す一覧と比べます。

[scripts/check-external-refs.sh の is_allowed](../../../../ca-chat-app/blob/v0.1.0/scripts/check-external-refs.sh#L20-L29)

```sh
# 許す指定(2026-12-27 に、配布物を確かめた)。
is_allowed() {
  case "$1" in
    # 要素と属性の、名前空間を表す文字列(Svelte の実行時の部分)。取得には、使われない。
    http://www.w3.org/1999/xhtml | http://www.w3.org/1999/xlink) return 0 ;;
    # Svelte の実行時の部分が、エラーの文面に添える、説明のページの場所。取得には、使われない。
    https://svelte.dev/e/*) return 0 ;;
  esac
  return 1
}
```

Svelte の実行時の部分には、`http://www.w3.org/1999/xhtml` のような文字列が入っています。名前として使うだけで、取りには行きません。`v0.1.0` の配布物で拾われたのは、この一覧に当たる16種類だけでした。

ソースコードではなく配布物を見るのは、依存物が持ち込むものも調べるためです(解釈)。自分のコードに書いていなくても、ライブラリの中に入っていれば見つかります。

写しの `index.html` に1行ずつ足して、試しました(2027-01-02)。

| 足したもの | 結果 |
|---|---|
| `<link rel="stylesheet" href="https://fonts.example.com/a.css">` | 止める |
| `<script src="//cdn.example.com/x.js"></script>` | 止める |
| `fetch(atob("aHR0…"))`(Base64 に変えた URL) | **通る** |

うっかり入れた参照は見つかります。隠そうとした参照は見つかりません。

## ロックファイル: 同じものを、入れる

`package.json` には、直接使う11個の依存物しか書いてありません。その依存物にも依存物があり、クライアントのロックファイルには193個が並んでいます。

| ファイル | 書いてあること |
|---|---|
| `client/package-lock.json`、`e2e/package-lock.json` | 入れるすべてのパッケージの版、取得先、中身のハッシュ値 |
| `server/go.sum` | モジュールごとの、中身のハッシュ値 |

版だけでなくハッシュ値も記録するので、同じ版の中身がすり替わっても気付けます。

入れるときの命令も選んでいます。`npm install` は、必要ならロックファイルを書き換えます。`npm ci` は、`package.json` と食い違えば失敗し、どちらのファイルも書き換えません([npm ci](https://docs.npmjs.com/cli/v11/commands/npm-ci)。2027-01-02 に確認)。`Dockerfile` が使うのは `npm ci` です。

`make lockfiles` が確かめるのは、ファイルが**あって、空でないこと**だけです。中身の食い違いは、ビルドの `npm ci` が見つけます。

既知の脆弱性がある版かどうかは、まだ調べていません。フェーズ1の中で道具を選ぶことになっています(ADR-0006「決定」の「加えないもの」、企画書の SEC-7)。

## なぜこうしたか

| 採らなかった案 | 理由 |
|---|---|
| コミットの時に検査する | 開発者の判断。ビルドとテストの命令の前に動かす |
| クライアントの `import` の向きを、専用の道具で調べる | 道具と設定が1組増える。ESLint は、もう入っている |
| 秘密の検出に、ほかの道具を使う | 比較はしていない。前のプロジェクトで確かめた道具を移した |

出所は、ADR-0006「検討した代替案」です。

規則を加えたら、わざと違反を書いて、検査が失敗することを1度確かめます(同「検出の確認」)。この資料の表も、同じ方法で作りました。設定を書き間違えた検査は、何も見つけずに「成功」と表示するからです。

## つまずきやすい点

- **`tools/apidoc` は、どの検査の対象でもない。** `server-lint` と `server-test` が見るのは `server/` だけです。道具を直したら、自分でテストを動かします([API のドキュメントを作る道具](05-api-doc-generator.md#道具もテストする))。
- **`svelte-check` と ESLint は、見るものが違う。** 型の誤りは ESLint では見つからず、禁じた書き方は `svelte-check` では見つかりません。
- **gitleaks は、`.gitignore` の対象も読む。** `gitleaks dir` は、作業の場所にあるファイルを調べます。ca-chat-app の `.env` に書くのは場所だけなので、引っかかりません。
- **エディターには、何も表示されない。** Go も Node.js も PC に入れない構成なので、結果は `make` の出力で見ます([ADR-0007](../../../../ca-chat-app/blob/v0.1.0/docs/adr/0007-local-development-environment.md)「帰結」)。

## 次に読む資料

[Docker と Compose](03-docker-and-compose.md)
