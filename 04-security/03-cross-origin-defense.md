# 別のサイトからの要求への防御

## この資料で分かること

- ほかのサイトを開いただけで、知らないうちに操作させられる仕組み(CSRF)
- 「出所」と「サイト」の違い
- `Host`、`Sec-Fetch-Site`、`Origin`、固定のヘッダーが、それぞれ何を見ているか
- 1つの守りをすり抜ける要求を、別の守りが止める様子

先に読む資料: [ログイン状態と Cookie](02-session-and-cookie.md)、[前置きの確認を、重ねる](../03-server/02-http-api.md#前置きの確認を重ねる)

「試した結果」は、`v0.1.0` のサーバーと、別の名前や別のポートで開いた画面を用意し、Playwright 1.66.1 の Chromium から要求を送って、サーバーに届いたヘッダーを記録したものです(2027-01-02)。

## 何が起こりうるか

アリスが ca-chat-app にログインしたまま、別のタブで悪意のあるページを開いたとします。そのページには、次のような仕掛けがあります。

<!-- 引用ではない -->
```html
<!-- 説明のために書いた例です。 -->
<form method="post" enctype="text/plain" action="http://localhost:8080/api/messages">
  <input name='{"body":"だまされた","a":"' value='"}'>
</form>
<script>document.forms[0].submit()</script>
```

開いただけで、アリスのブラウザが ca-chat-app へ要求を送ります。もし Cookie が添えられ、サーバーが受け付ければ、アリスが送ったことになります。

これを CSRF(クロスサイトリクエストフォージェリ)と呼びます。攻撃者は、アリスの資格を**知りません**。ブラウザが自動で添えることを利用しています。

### ブラウザは、読むのは止めるが、送るのは止めない

ブラウザには、同一オリジンポリシーという守りがあります。あるページのプログラムは、別の出所の応答を読めません。しかし、フォームやリンクのように**送ること**は、多くの場合に許されています([MDN「Same-origin policy」](https://developer.mozilla.org/en-US/docs/Web/Security/Defenses/Same-origin_policy)「Cross-origin network access」。2027-01-02 に確認)。

送った時点で、メッセージは保管されてしまいます。応答を読めないことは、守りになりません。

ca-chat-app の決まり(CMN-03)は、さらに厳しいものです。状態を変えるかどうかによらず、**別の出所の画面からの要求を、すべて断ります**。履歴の取得のような、読むだけの要求も対象です。

## 出所とサイト

似た言葉ですが、広さが違います。

- **出所**(オリジン): スキーム、ホスト、ポートの組
- **サイト**: スキームと、登録できるドメインの組。ポートとサブドメインは見ない

アプリが `http://localhost:8080` の時、ほかの画面との関係は次のようになります。

| 画面 | 出所 | サイト |
|---|---|---|
| `http://localhost:8080` | 同じ | 同じ |
| `http://localhost:9000` | 違う(ポート) | **同じ** |
| `http://evil.example:9000` | 違う | 違う |

2行目に注意してください。`SameSite` という名前のとおり、Cookie の指定が見るのは**サイト**です。同じ PC の別のポートで動く画面や、本番での別のサブドメインは、「同じサイト」として通ります。

## 守りを重ねる

```mermaid
flowchart TD
  B["ブラウザ<br>SameSite=Strict の<br>Cookie を添えるか"] --> H["1. Host<br>宛てた名前"]
  H --> O["2. 送信元の情報<br>Sec-Fetch-Site<br>Origin"]
  O --> C["3. X-Chat-Client<br>固定のヘッダー"]
  C --> U["ユースケース<br>Cookie の資格を<br>確かめる"]
```

最初の1つはブラウザの働き、1から3はサーバーの確認です。どれで断っても、応答は同じ 403 `forbidden` です。

## 1. 宛てた名前を確かめる

[httpapi/origin.go の allowedHostOnly](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/httpapi/origin.go#L21-L31)

```go
// allowedHostOnly は、要求が宛てた名前(Host)から、ポートを除いたものが、受け付ける名前と一致する要求だけを、next へ渡す。
// 端末の配布物を含む、すべてに当てる。第三者のドメインの名前解決を、サーバーのアドレスへ向け直す攻撃を、拒むためである。
func (h *Handler) allowedHostOnly(next http.Handler) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if !strings.EqualFold(hostName(r.Host), h.cfg.AllowedHost) {
			h.reject(w, inport.ReasonCrossOrigin)
			return
		}
		next.ServeHTTP(w, r)
	})
}
```

`Host` は、ブラウザが「どの名前のサーバーに宛てたか」を書くヘッダーです。受け付けるのは、起動時に指定した名前(`localhost`)だけです。

当たり前の確認に見えますが、これだけが止める攻撃があります。**DNS rebinding** です。

```mermaid
sequenceDiagram
  participant A as アリスのブラウザ
  participant E as 攻撃者のサーバー
  participant C as ca-chat-app
  A->>E: http://rebind.example を開く
  E-->>A: 仕掛けのあるページ
  Note over E: rebind.example の行き先を<br>ca-chat-app の<br>アドレスに変える
  A->>C: fetch("/api/session")<br>Host: rebind.example
  Note over A: ブラウザから見ると<br>同じ出所への要求
  C-->>A: 403 forbidden
```

名前の行き先(IP アドレス)は、名前の持ち主が決められます。ページを渡した後で、行き先をアリスの PC に変えると、ブラウザは「同じ `rebind.example` への要求」として ca-chat-app に届けます([CAPEC-275: DNS Rebinding](https://capec.mitre.org/data/definitions/275.html)。2027-01-02 に確認)。自分の PC だけで動かしていても、外から届く道になります。

ブラウザにとっては同じ出所なので、独自のヘッダーも付けられ、応答も読めます。試した結果、届いた要求はこうでした。

```text
GET /api/session  Host: rebind.example:8082  X-Chat-Client: 1
Sec-Fetch-Site なし、Origin なし  →  403
```

2と3の確認は、どちらもすり抜けています。止めたのは `Host` だけです。`Host` には、ブラウザが宛てたつもりの名前が正直に書かれます。

この確認は、画面のファイルを含む**すべて**の要求に当てます。

## 2. 送信元の情報を見る

[httpapi/origin.go の fromSameOrigin](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/httpapi/origin.go#L67-L88)

```go
// fromSameOrigin は、送信元の情報が、別の出所を示していないかを返す。
//
//   - Sec-Fetch-Site があれば、same-origin か none だけを通す。none は、利用者が、自分で開いた要求である。
//   - Sec-Fetch-Site がなく、Origin があれば、名前とポートが、Host と一致するものだけを通す。
//   - どちらもない要求(ブラウザでないものからの要求)は、通す。配信の接続のほかは、固定のヘッダーを、別に確かめる。
func fromSameOrigin(r *http.Request) bool {
	if sites, present := r.Header["Sec-Fetch-Site"]; present {
		for _, site := range sites {
			if site != "same-origin" && site != "none" {
				return false
			}
		}
		return true
	}
	for _, origin := range r.Header["Origin"] {
		u, err := url.Parse(origin)
		if err != nil || u.Host == "" || !strings.EqualFold(u.Host, r.Host) {
			return false
		}
	}
	return true
}
```

`Sec-Fetch-Site` は、「この要求を起こしたページと、宛先の関係」をブラウザが書くヘッダーです([MDN「Sec-Fetch-Site」](https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/Sec-Fetch-Site)。2027-01-02 に確認)。

| 値 | 意味 | 扱い |
|---|---|---|
| `same-origin` | 同じ出所 | 通す |
| `none` | 利用者が自分で開いた(アドレスの入力、ブックマークなど) | 通す |
| `same-site` | 出所は違うが、同じサイト | 断る |
| `cross-site` | 別のサイト | 断る |

`Sec-` で始まる名前のヘッダーは、ページのプログラムからは設定できません([Fetch の規格「Forbidden request-header」](https://fetch.spec.whatwg.org/#forbidden-request-header)。2027-01-02 に確認)。攻撃者のページが `same-origin` と名乗ることはできない、ということです。

このヘッダーがない要求では、代わりに `Origin` を見ます。要求を起こしたページの出所が入っています。サンドボックスの中のページなどが送る `null` は、ホストの名前を読み取れないので断ります。

どちらもない要求は**通します**。古いブラウザか、`curl` のようなブラウザでない道具だからです。CMN-03 が防ぎたいのは「利用者のブラウザを通じて送られた要求」です。ただし、次の確認が待っています。

## 3. 固定のヘッダーを求める

[httpapi/origin.go の api](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/httpapi/origin.go#L33-L42)

```go
// api は、sameOriginOnly の確認に加えて、固定のヘッダーがある要求だけを、next へ渡す。配信の接続を除く、/api/ の経路に当てる。
func (h *Handler) api(next http.HandlerFunc) http.Handler {
	return h.sameOriginOnly(func(w http.ResponseWriter, r *http.Request) {
		if _, present := r.Header[clientHeader]; !present {
			h.reject(w, inport.ReasonCrossOrigin)
			return
		}
		next(w, r)
	})
}
```

クライアントは、すべての要求に `X-Chat-Client: 1` を付けます。

[client/src/api/transport.ts の request の一部](../../../../ca-chat-app/blob/v0.1.0/client/src/api/transport.ts#L137)

```ts
  const init: RequestInit = { method, headers: { [CLIENT_HEADER]: '1' } };
```

値は秘密ではなく、サーバーも見ません。ソースコードを読めば誰でも知ることができます。それがなぜ守りになるのでしょうか。

**別の出所のページは、独自のヘッダーを付けた要求を、勝手には送れない**からです。フォームには、ヘッダーを付ける手段がありません。`fetch` で付けると、ブラウザは先に `OPTIONS` という別の要求を送り、「このヘッダーを付けた要求を受け付けるか」をサーバーに尋ねます。プリフライトと呼ばれる確認です([MDN「CORS」](https://developer.mozilla.org/en-US/docs/Web/HTTP/Guides/CORS)「Preflighted requests」。2027-01-02 に確認)。

```mermaid
sequenceDiagram
  participant E as 別の出所のページ
  participant B as ブラウザ
  participant S as ca-chat-app
  E->>B: fetch(X-Chat-Client: 1)
  B->>S: OPTIONS(送ってよいか)
  S-->>B: 403。許可のヘッダーなし
  B-->>E: 失敗
  Note over B,S: 本来の要求は<br>送られない
```

試した結果でも、サーバーに届いたのは `OPTIONS` だけでした。

OWASP の資料は、この方法を API 向きの守りとして挙げています([Cross-Site Request Forgery Prevention Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Cross-Site_Request_Forgery_Prevention_Cheat_Sheet.html)「Employing Custom Request Headers for AJAX/API」。2027-01-02 に確認)。

2があるのに3を加えたのは、2が**ブラウザが情報を付けてくれること**に頼っているためです。3は、付けてくれないブラウザでも働きます。開発者は、対応するブラウザの範囲に守りを依存させないことを選びました([ADR-0010](../../../../ca-chat-app/blob/v0.1.0/docs/adr/0010-login-state-credential.md)「理由」)。

**この守りは、別の出所からの利用を許す応答を出すと崩れます。** `Access-Control-Allow-Origin` などを返すと、プリフライトが通るようになります。ca-chat-app は、画面と API を同じ出所で配り、このヘッダーを一切出しません。

## 試した結果

アリスがログインしたブラウザで、2つの画面から要求を送りました。表は、サーバーに届いた内容です。応答は、どれも 403 でした。

| 送り方 | 届いたもの | `Sec-Fetch-Site` | Cookie |
|---|---|---|---|
| **`http://evil.example:9000` から** | | | |
| `fetch`(GET) | GET | `cross-site` | なし |
| `fetch`(GET、固定のヘッダー付き) | OPTIONS だけ | `cross-site` | なし |
| `fetch`(POST、文字だけの本体) | POST | `cross-site` | なし |
| フォームの送信 | POST | `cross-site` | なし |
| WebSocket | GET | **なし** | なし |
| **`http://localhost:9000` から** | | | |
| `fetch`(GET) | GET | `same-site` | **あり** |
| `fetch`(GET、固定のヘッダー付き) | OPTIONS だけ | `same-site` | なし |
| `fetch`(POST、文字だけの本体) | POST | `same-site` | **あり** |
| フォームの送信 | POST | `same-site` | **あり** |
| WebSocket | GET | **なし** | **あり** |

読み取れることが3つあります。

- **別のサイトからは、Cookie が付かない。** `SameSite=Strict` の働きです。
- **同じサイトの別の出所からは、Cookie が付く。** `SameSite` だけに頼っていたら、通っていました。OWASP の資料も、`SameSite` は補助の守りで、CSRF への対策の代わりにはならないとしています(同上「Limitations of SameSite」)。
- **WebSocket には `Sec-Fetch-Site` が付かない。** 止めたのは `Origin` の確認です。

## WebSocket だけは、守りが1枚少ない

ブラウザの `WebSocket` には、ヘッダーを加える手段がありません。そのため、`/api/stream` には3を当てず、1と2だけを当てます。

しかも、WebSocket には同一オリジンポリシーが働きません。別の出所のページでも接続でき、届いたメッセージも読めてしまいます。サーバーが `Origin` を見て断る必要があります([WebSocket Security Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/WebSocket_Security_Cheat_Sheet.html)「Authentication and Authorization」。2027-01-02 に確認)。

ライブラリの `coder/websocket` も、既定で `Origin` を確かめます。ca-chat-app は、その検査を緩めないことも決めています([ADR-0003](../../../../ca-chat-app/blob/v0.1.0/docs/adr/0003-client-server-communication.md)「決定」)。

## 画面のファイルには、2と3を当てない

`/` や `/assets/` に当てるのは、`Host` の確認だけです。

ほかのサイトに置かれたリンクから ca-chat-app を開くと、その要求は `cross-site` になります。ここで断ると、リンクが使えません。メールをブラウザで読んでいる人が、案内のリンクを開く場合も同じです。画面のファイルは誰に渡しても同じ内容で、利用者の情報を含まないので、渡して構いません。

開いた画面が送る要求は `same-origin` になるので、そこから先は通ります。

## なぜこうしたか

| 採らなかった案 | 理由 | 出所 |
|---|---|---|
| 状態を変える要求だけを断る(標準ライブラリの `CrossOriginProtection`) | GET を常に通すので、履歴の取得を断れない。CMN-03 はすべての要求を対象とする | ADR-0003 |
| `Host` を確かめない | DNS rebinding を止められない | ADR-0003 |
| `SameSite` と送信元の情報だけにする | 守りが、ブラウザの対応に依存する | ADR-0010 |
| CSRF トークン(要求ごとに照らす値)を使う | 配る要求、ログイン前の要求のための値、照合が増える。別の出所からの利用を許すことになれば、候補になる | ADR-0010 |
| 配布物にも送信元の確認を当てる | ほかのサイトのリンクから開けなくなる | ADR-0003 |

CSRF トークンは、OWASP の資料が Cookie で認証するアプリの基本の守りとしているものです。サーバーで画面を組み立て、フォームで送るアプリなら、固定のヘッダーは使えないので、トークンを選ぶことになります(解釈)。

## つまずきやすい点

- **`curl` で試すと 403 になる。** `-H 'X-Chat-Client: 1'` を付けてください。付ければ通ります。この守りが相手にしているのは、利用者のブラウザです。自分の資格で `curl` を使う人は、なりすましではありません。
- **CORS は、守りを強くする設定ではない。** 許可を**加える**仕組みです。「CORS のエラーが出たので許可する」と、3の守りが外れます。
- **開発用のサーバーを別のポートで動かすと、403 になる。** 出所が変わるためです。ca-chat-app は、ビルドしたファイルを Go のサーバーから配って動かします。
- **ログインの要求も対象になる。** 「まだログインしていないのだから安全」とは言えません。攻撃者のアカウントで勝手にログインさせ、そこに書き込ませる攻撃があるためです。
- **入り込んだプログラムには効かない。** アプリの画面の中で動くプログラムは、同じ出所です。ここまでの守りは、すべて通ります。これを防ぐのは、[入力を、プログラムにしない](05-rate-limit-and-information-leak.md#入力をプログラムにしない)ことです。

## 次に読む資料

資格は、Cookie のほかに、もう1つの道でも運ばれます。メールのリンクです。[メールのリンクと一時的な資格](04-tokens-and-links.md) で扱います。
