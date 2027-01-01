# メールとログ

## この資料で分かること

- メールを1通送るまでに、サーバーと受け口が交わすやり取り
- 日本語の件名と本文が、どんな形で運ばれるか
- 相手が応答しないときに、確実にあきらめる方法
- 何をログに残し、何を残さないか。それをどう守っているか

先に読む資料: [そのほかの出力側のアダプター](../02-clean-architecture/08-outbound-adapters-others.md)

`smtpnotice` と `eventlog` の層としての役割は、[そのほかの出力側のアダプター](../02-clean-architecture/08-outbound-adapters-others.md)で説明しました。この資料では、メールとログの道具としての側を見ます。

## メール

### 誰に送るのか: Mailpit

開発中のアプリから、本物のメールアドレスへ送ってしまう事故は避けたいものです。ca-chat-app は、**受け取ったメールを外へ送らずに溜める受け口**を、Compose の中に置いています。[Mailpit](https://mailpit.axllent.org/docs/) です。

```mermaid
flowchart LR
  A["app"] -->|"SMTP<br>mail:1025"| M["mail<br>Mailpit"]
  B["ブラウザ"] -->|"HTTP<br>127.0.0.1:8025"| M
  E["E2E テスト"] -->|"SMTP、HTTP"| MT["mail-test<br>別のコンテナ"]
```

[compose.yaml の mail](../../../../ca-chat-app/blob/v0.1.0/compose.yaml#L80-L90)

```yaml
    image: axllent/mailpit:v1.35.1
    command:
      - "--smtp"
      - "0.0.0.0:1025"
      - "--listen"
      - "0.0.0.0:8025"
      # 新しい版の確認(外部との通信)を止める。
      - "--disable-version-check"
      # 案内を読む画面が受け付ける名前。ポートは、見ない。localhost と ::1 は、指定に依らず、受け付ける。
      - "--allowed-hosts"
      - "127.0.0.1"
```

宛先がどんなアドレスでも受け付けるので、動かして確かめるのに、実在のアドレスは要りません。外へ中継する機能もありますが、設定を与えていません。届いたメールは、ブラウザで `http://127.0.0.1:8025` を開くと読めます。

E2E テストは、同じ道具の HTTP の取得口からメールを読み、リンクを取り出して登録を続けます。受け口を別のコンテナにしているので、手で試しているメールと混ざりません。

### SMTP のやり取り

SMTP は、メールを渡すための手順です。1行送っては返事を待つ、会話のような形をしています。

```mermaid
sequenceDiagram
  participant N as smtpnotice
  participant M as 受け口
  N->>M: 接続
  M-->>N: 220
  N->>M: EHLO localhost
  M-->>N: 250
  N->>M: MAIL FROM:<差出人>
  M-->>N: 250
  N->>M: RCPT TO:<宛先>
  M-->>N: 250
  N->>M: DATA
  M-->>N: 354(内容をどうぞ)
  N->>M: ヘッダー、空行、本文、「.」だけの行
  M-->>N: 250(受け付けた)
  N->>M: QUIT
```

返事の数は、2で始まれば成功、3で始まれば続きを待っている、4か5で始まれば失敗です([RFC 5321「4.2.1. Reply Code Severities and Theory」](https://www.rfc-editor.org/rfc/rfc5321#section-4.2.1)。2027-01-02 に確認)。

コードは、この順のとおりに並んでいます。

[smtpnotice/smtpnotice.go の deliver](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/smtpnotice/smtpnotice.go#L102-L129)

```go
	client, err := smtp.NewClient(conn, "")
	if err != nil {
		return errGreeting
	}
	if err := client.Hello("localhost"); err != nil {
		return errGreeting
	}
	if err := client.Mail(n.from); err != nil {
		return errSender
	}
	if err := client.Rcpt(to); err != nil {
		return errRcpt
	}
	w, err := client.Data()
	if err != nil {
		return errContent
	}
	if _, err := w.Write(msg); err != nil {
		return errContent
	}
	// 受け口は、内容の終わりを受けて、受け付けたかどうかを返す。
	if err := w.Close(); err != nil {
		return errContent
	}
	// 受け付けられた後である。終わりの挨拶の失敗は、送れなかったことに、ならない。
	_ = client.Quit()
	return nil
}
```

`net/smtp` には、1回の呼び出しで送る `smtp.SendMail` もあります。それを使わずに1段ずつ書いているのは、時間の期限を付け、どの段階で失敗したかを自分の文面で返すためです(解釈)。

**`w.Close()` のエラーを必ず見る。** `Write` が成功しても、受け口が受け付けたかは分かりません。`Close` が内容の終わりを伝え、返事を読みます。ここを見落とすと、断られたメールを「送れた」と扱ってしまいます。

**`Quit` のエラーは見ない。** もう受け付けられた後だからです。別れの挨拶に失敗しても、メールは届いています。

`net/smtp` は新しい機能を受け付けない、と文書にあります([net/smtp](https://pkg.go.dev/net/smtp)「Overview」。2027-01-02 に確認)。使えなくなるわけではありません。送るのは文字だけのメールなので足りている、という判断です([ADR-0013](../../../../ca-chat-app/blob/v0.1.0/docs/adr/0013-notice-delivery.md)「検討した代替案」)。

### 期限を守る

受け口が途中で黙ってしまうと、返事を待ち続けることになります。送信には5秒の期限があります。クライアントが応答を待つ10秒(CMN-08)より短くして、待ちきれずにあきらめられる前に、こちらから答えを返すためです。

ところが、`net/smtp` の操作は `ctx` を受け取りません。期限が来たことを、どう伝えるのでしょうか。

[smtpnotice/smtpnotice.go の deliver の前半](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/smtpnotice/smtpnotice.go#L91-L100)

```go
// deliver は、接続して、1通を渡す。ctx が終われば、接続の読み書きを、その時点で失敗させる。
func (n *Notifier) deliver(ctx context.Context, to string, msg []byte) error {
	var dialer net.Dialer
	conn, err := dialer.DialContext(ctx, "tcp", n.addr)
	if err != nil {
		return errConnect
	}
	defer func() { _ = conn.Close() }()
	stop := context.AfterFunc(ctx, func() { _ = conn.SetDeadline(time.Unix(1, 0)) })
	defer stop()
```

`context.AfterFunc` は、`ctx` が終わったときに関数を呼びます。呼ばれるのは、接続の期限を**過去の時刻**に変える関数です。期限を過ぎた接続では、待っている読み書きがその場で失敗します。`client` の操作はエラーで戻り、`deliver` も終わります。

`ctx` を知らない道具に、`ctx` の終わりを伝える橋渡しです。期限だけでなく、要求が途中で切られたときにも効きます。

[TestSendTimesOut](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/smtpnotice/smtpnotice_test.go#L423-L440) は、接続の直後から内容の終わりまで、6つの段階のどこで黙られても、期限で終わることを確かめています。

### メールの中身

メールは、ヘッダー、空行、本文の順に並んだ文字です。`v0.1.0` が作った、再設定の案内の冒頭です(2027-01-02 に、テスト用の値で作った)。

```text
From: <no-reply@localhost>
To: <himitsu.contact+tag@example.test>
Subject: =?utf-8?b?44OR44K544Ov44O844OJ44Gu5YaN6Kit5a6a44Gu44GU5qGI5YaF?=
Date: Mon, 28 Dec 2026 10:30:45 +0000
MIME-Version: 1.0
Content-Type: text/plain; charset=utf-8
Content-Transfer-Encoding: base64

44OB44Oj44OD44OI44Gu44CB44OR44K544Ov44O844OJ44Gu5YaN6Kit5a6a44Gu55Sz44GX6L68
44G/44GM44GC44KK44G+44GX44Gf44CCDQoNCuasoeOBruihjOOBjeWFiOOCkumWi+OBhOOBpuOA
```

読めない文字は、暗号ではありません。メールはもともと ASCII の文字だけを運ぶ仕組みなので、日本語を英数字に置き換えています。

| 場所 | 決まり | 使っているもの |
|---|---|---|
| 件名 | `=?文字の種類?方式?中身?=` の形([RFC 2047](https://www.rfc-editor.org/rfc/rfc2047#section-2)) | `mime.BEncoding.Encode` |
| 本文 | Base64。1行は76文字まで([RFC 2045「6.8.」](https://www.rfc-editor.org/rfc/rfc2045#section-6.8)) | `encoding/base64` と、自分で書いた折り返し |
| 日時 | 差出人とともに、必ず要る([RFC 5322「3.6.」](https://www.rfc-editor.org/rfc/rfc5322#section-3.6)) | 操作の時刻 |
| 行の終わり | CRLF(`\r\n`) | `strings.ReplaceAll` |

どれも 2027-01-02 に確かめました。英語の件名は、そのまま `Subject: Reset your password` になります。

[smtpnotice/smtpnotice.go の message の前半](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/smtpnotice/smtpnotice.go#L132-L142)

```go
func message(from, to string, sentAt time.Time, subject, body string) []byte {
	var b bytes.Buffer
	header := func(name, value string) { fmt.Fprintf(&b, "%s: %s\r\n", name, value) }
	header("From", "<"+from+">")
	header("To", "<"+to+">")
	header("Subject", mime.BEncoding.Encode("utf-8", subject))
	header("Date", sentAt.UTC().Format(time.RFC1123Z))
	header("MIME-Version", "1.0")
	header("Content-Type", "text/plain; charset=utf-8")
	header("Content-Transfer-Encoding", "base64")
	b.WriteString("\r\n")
```

### 宛先から、ヘッダーを増やされないために

ヘッダーは行で区切られます。もし宛先に改行を入れられたら、`Bcc:` のような行を足して、別の人にも送らせることができます。メールヘッダーインジェクションと呼ばれる攻撃です。

ca-chat-app では、メールに入る利用者の入力は宛先だけです。それは `domain.Contact` という、区切りの文字と改行を通さない検証を通った値です(ADR-0013「理由」)。アダプターの引数の型が `string` ではなく `domain.Contact` なので、検証していない文字列は渡せません。`net/smtp` も、`MAIL` と `RCPT` の値に改行があればエラーにします。

### 本番では、このまま使わない

この送り方には、認証も暗号化もありません。相手が同じ Compose の中のコンテナだから成り立っています。リンクには再設定の資格が入るので、そのまま外へ送れば、途中で読まれる恐れがあります。

本番の環境で使う手段は、まだ決めていません(ADR-0013「決定」の「選定しないもの」)。替えるときに変わる場所は、[差し替えの表](../02-clean-architecture/08-outbound-adapters-others.md#差し替えるとどこが変わるか)にあります。

## ログ

### どこに、どんな形で出るか

ログは、標準エラー出力に1行ずつ出します。ファイルには書きません。Compose で動かしていれば、`docker compose logs app` で読めます。

形は、標準ライブラリの `log/slog` が決めます。

```text
time=2026-12-28T01:02:03.456Z level=WARN msg=login_required operation=logout source=192.0.2.1
```

`名前=値` が並ぶ形です。「誰かがログアウトに失敗しました」のような文にすると、人には読めても、後から数えたり絞ったりするのが大変です。`msg=login_failed` で検索すれば、ログインの失敗だけが集まります。

### 3か所から出る

| 出どころ | 内容 | 例 |
|---|---|---|
| `eventlog`(ユースケースが呼ぶ) | 仕様が定めた出来事と、処理の失敗 | `msg=login_failed` |
| `httpapi` | ハンドラーの中で起きた失敗、待ち行列のあふれ | `msg=要求の処理に、失敗した` |
| `cmd/server` | 起動、停止 | `msg=待ち受けを、始める` |

ほとんどはユースケースから出ます。「誰が」「なぜ断られたか」を知っているのが、ユースケースだからです。要求が1つ来るたびに1行残す、いわゆるアクセスログはありません。

### 出来事を、型で決める

[outport/outport.go の Event](../../../../ca-chat-app/blob/v0.1.0/server/internal/outport/outport.go#L373-L382)

```go
// Event は、記録する出来事。Actor と Subject は、ない場合に、空である。入力の値を、含めない(CMN-04)。
type Event struct {
	At        time.Time
	Kind      EventKind
	Operation string        // 操作の名前(定数)
	Source    string        // 送信元。時間で呼ばれた操作では、空である
	Actor     domain.UserID // 要求を行った利用者
	Subject   domain.UserID // ログインした利用者、入力された連絡先に当たる利用者、または、秘密を置き換えた利用者(再設定の完了)
	Err       error         // 処理の失敗の場合の、エラー
}
```

自由な文字列を渡す口はありません。種類(`Kind`)は、`outport` に並んだ定数から選びます。[CMN-12](../../../../ca-chat-app/blob/v0.1.0/docs/spec.md) が挙げた出来事と対応しています。

`Actor` と `Subject` は、別のものです。

| 項目 | 意味 | ログインの失敗では |
|---|---|---|
| `Actor` | 要求を行った利用者。確かめられた場合だけ入る | 空。まだ誰だか分からない |
| `Subject` | 出来事の対象になった利用者 | 入力されたメールアドレスに当たる利用者 |

この区別がないと、「アリスのアカウントに、誰かがログインしようとした」を「アリスがログインに失敗した」と読み違えます。

重さ(`level`)は、成功した操作が `INFO`、拒否が `WARN`、処理の失敗が `ERROR` です。

### 残さないものを、決めておく

CMN-04 は、ログに出してはいけないものを挙げています。メッセージの本文、パスワード、資格、メールアドレス、識別名、表示名です。利用者は、システムが決めた識別子で示します。

ログは、本番のデータベースより多くの人の目に触れ、長く残りがちです。データベースでパスワードを守っても、ログに出ていれば意味がありません(解釈)。

守り方は、層ごとに重ねてあります。

| 守り方 | 場所 |
|---|---|
| 本文やメールアドレスの項目が、そもそもない | `outport.Event` |
| どの書式で出しても、`(伏せた値)` になる | `domain.Secret`、`domain.Token`([値を見せない型](../02-clean-architecture/03-domain.md#値を見せない型)) |
| エラーの文面に、入力の値を入れない | すべての層の `errors.New` と `fmt.Errorf` |
| 外から来たエラーを、包まずに替える | `smtpnotice`、`sqldb` |
| PostgreSQL 自身のログに、当たった値を出さない | `compose.yaml`([PostgreSQL の資料](04-postgresql-and-pgx.md#保管先のログに値を残さない)) |

3つ目は、人が守る決まりです。そこで、失敗を起こしてエラーの文面を調べるテストがあります([TestAccountErrorsDoNotContainInput](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/pgstore/accounts_test.go#L393-L412) など)。

### 1件が、1行のままである

ログに利用者の入力が混じると、別の危険があります。値に改行を入れて、**うその1行を作る**ことです。

[eventlog/eventlog_test.go の TestRecordKeepsOneLine](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/eventlog/eventlog_test.go#L60-L76)

```go
// 空白、改行、引用符、「=」を含む値は、引用され、1件が、1行のままである。値から、別の項目や、別の行を、作れない。
func TestRecordKeepsOneLine(t *testing.T) {
	got := record(
		outport.Event{At: at, Kind: outport.EventFailure, Err: errors.New("1行目\n2行目\r\u2028 actor=\"偽\" level=INFO")},
		outport.Event{At: at, Kind: outport.EventLoginSucceeded, Source: "a\nb"},
	)
	lines := strings.Split(strings.TrimSuffix(got, "\n"), "\n")
	if len(lines) != 2 || strings.ContainsAny(got, "\r\u2028") {
		t.Fatalf("1件が、1行でない: %q", got)
	}
	if want := `error="1行目\n2行目\r\u2028 actor=\"偽\" level=INFO"`; !strings.HasSuffix(lines[0], want) {
		t.Errorf("引用が違う: %s", lines[0])
	}
	if want := `level=INFO msg=login_succeeded source="a\nb"`; !strings.HasSuffix(lines[1], want) {
		t.Errorf("引用が違う: %s", lines[1])
	}
}
```

`slog.TextHandler` は、空白、表示できない文字、`"`、`=` を含む値を引用符で囲みます([log/slog「TextHandler.Handle」](https://pkg.go.dev/log/slog#TextHandler.Handle)。2027-01-02 に確認)。改行は `\n` という2文字になるので、行は増えません。文字列を自分でつないでログを作ると、この守りがなくなります。

複数の goroutine が同時に書いても、行は混ざりません。1件につき、書き込みは順番に1回だけ行われるためです(同上)。ただし、順番がそろうのは**同じ `slog` のハンドラーの中だけ**です(HTTP のハンドラーとは別のもので、1件の書き出しを受け持つ部品です)。ca-chat-app には、このハンドラーが3つあり、同じ標準エラー出力に書きます。1件を1回の書き込みで出すので、実際に混ざることは考えにくいです(解釈)。

### slog.Logger を使わない理由

`httpapi` は `h.log.Error("…", "operation", operation)` と書きます。ふつうの使い方です。`eventlog` は、`slog.NewRecord` で1件を作り、ハンドラーに直接渡します。

違いは時刻です。`Logger` は、呼ばれた時の時刻を付けます。`eventlog` は、ユースケースが操作の最初に取った時刻(`event.At`)を付けます。保管した日時とログの時刻がそろい、テストでも時刻を決められます([Record の引用](../02-clean-architecture/08-outbound-adapters-others.md#eventlog-出来事の記録))。

`h.log.Error` の引数は、名前と値を交互に並べます。数がずれてもコンパイルは通るので、数えてください。

## なぜこうしたか

| 採らなかった案 | 理由 | 出所 |
|---|---|---|
| メールのライブラリを使う | 添付や HTML など、使わない機能のためのもの。文字だけなら標準ライブラリで送れる | ADR-0013「検討した代替案」 |
| 外部のメール送信サービスを、開発中から使う | 開発環境の外へ送ることになる | 同上 |
| メールの文を、言語ごとのファイルに置く | 片方の言語が欠けても、コンパイルで止まらない | 同上 |
| 送れなかったメールを溜めて、送り直す | 溜める仕組みが増える。届かなければ、申し込み直せる | 同上 |
| 記録を、ハンドラーが出す | 誰が、なぜ断られたかを、ハンドラーは知らない | 観察記録 [O-11](../../../../ca-chat-app/blob/v0.1.0/docs/observations.md#o-11) |

## つまずきやすい点

- **メールの画面は、`127.0.0.1` で開く。** `localhost` で開くと、アプリの Cookie がその画面にも送られます([理由](../04-security/02-session-and-cookie.md#つまずきやすい点))。
- **メールが届かないときは、ログを見る。** 再設定とメールアドレスの変更は、送信に失敗しても画面には成功と出ます。`level=ERROR` の行に `smtpnotice: …` とあれば、どの段階で失敗したかが分かります。
- **再設定のメールが来ないのは、登録がないからかもしれない。** その場合、画面の表示は同じで、失敗の記録も残りません。誤りではなく、登録の有無を知らせないための仕様です。
- **ログの時刻は UTC。** `eventlog` が受け取る時刻には、コンテナの時差の設定が反映されます。今の構成では UTC です。メールの `Date` は、コードで UTC に直しています。
- **`source` が、どの要求でも同じアドレスになる。** Compose で動かすと、要求は Docker のネットワークを通って届くので、`172.…` のようなアドレスになります。頻度の上限を「送信元ごと」に数える動きを試すときは、どのブラウザも同じ送信元として数えられます。
- **コンテナを作り直すと、ログもメールも消える。** 残す仕組みは、まだありません。

## 次に読む資料

サーバーの技術の資料は、ここまでです。パスワードの保管やログイン状態の仕組みは [パスワードの保管](../04-security/01-password-storage.md)から、画面の側は [Svelte、TypeScript、Vite](../05-client/01-svelte-typescript-vite.md)から始められます。
