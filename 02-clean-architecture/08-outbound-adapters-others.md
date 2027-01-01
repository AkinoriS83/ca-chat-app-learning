# そのほかの出力側のアダプター

## この資料で分かること

- 配信、計数、パスワードの計算、メール、記録の5つのアダプターが、何を持ち、何を知らないか
- 出力ポートの約束が、短いコードでどう守られているか
- アダプターを差し替えるとき、どこまで変わるか

先に読む資料: [保管のアダプター](07-outbound-adapter-pgstore.md)

## 5つのアダプター

どれも1つの出力ポートを実装し、`import` してよい層は `outport` と `domain` だけです。

| パッケージ | 出力ポート | 使う技術 | 知らないこと |
|---|---|---|---|
| [memdelivery](../../../../ca-chat-app/tree/v0.1.0/server/internal/adapter/memdelivery) | `Delivery` | メモリの中の `map` | 会話の参加者は誰か、相手が WebSocket であること |
| [memlimit](../../../../ca-chat-app/tree/v0.1.0/server/internal/adapter/memlimit) | `Limiter` | メモリの中の `map` | 今の時刻、上限の回数、何を数えているか |
| [secrethash](../../../../ca-chat-app/tree/v0.1.0/server/internal/adapter/secrethash) | `SecretHasher` | Argon2id | パスワードの長さの規則、誰のパスワードか |
| [smtpnotice](../../../../ca-chat-app/tree/v0.1.0/server/internal/adapter/smtpnotice) | `Notifier` | SMTP | なぜ送るのか、送れなかったらどうするか |
| [eventlog](../../../../ca-chat-app/tree/v0.1.0/server/internal/adapter/eventlog) | `EventLog` | `log/slog` | どの出来事を記録すべきか |

右端の列が、この資料の中心です。アダプターは**手段だけを持ち、判断を持ちません**。

## memdelivery: 配信の宛先

接続中の端末へ届けるための口を、メモリに持ちます。

[memdelivery/memdelivery.go の Registry と registration](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/memdelivery/memdelivery.go#L16-L30)

```go
// Registry は、outport.Delivery を実装する。登録の集まりを持つ。
type Registry struct {
	mu sync.Mutex
	// registrations は、登録の番号から、登録を引く。
	registrations map[uint64]registration
	// next は、次の登録に付ける番号。
	next uint64
}

// registration は、1つの口の登録。
type registration struct {
	user    domain.UserID
	session domain.SessionID
	sink    outport.MessageSink
}
```

持っているのは接続ではなく、`outport.MessageSink` という口です。中身は、ユースケースがハンドラーの口を包んだものです。

[memdelivery/memdelivery.go の Deliver](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/memdelivery/memdelivery.go#L51-L67)

```go
// Deliver は、宛先の利用者に結び付いた、すべての口へ渡す。
//
// 排他を持ったまま、口を呼ばない。口が、登録と解除を呼んでも、止まらないようにするためである。Terminate も、同じである。
func (r *Registry) Deliver(recipients []domain.UserID, conv domain.Conversation, msg domain.Message) {
	r.mu.Lock()
	var targets []outport.MessageSink
	for _, reg := range r.registrations {
		if slices.Contains(recipients, reg.user) {
			targets = append(targets, reg.sink)
		}
	}
	r.mu.Unlock()

	for _, sink := range targets {
		sink.Deliver(conv, msg)
	}
}
```

宛先(`recipients`)は引数で受け取ります。会話の参加者に届けると決めたのはユースケースです。`conv` も受け取りますが、中を見ずに口へ渡すだけです。

### ロックを持ったまま、外のコードを呼ばない

`Deliver` は2段階になっています。ロックを持っている間に届ける相手を書き出し、ロックを放してから呼びます。

`sync.Mutex` は、同じ goroutine からでも二重に取れません。もし口の中から登録の解除が呼ばれると、解除もロックを待つので、そこで止まります。口の中身は別の層のコードで、何をするかをこのアダプターは決められません。そこで、**何をされても止まらない形**にしてあります。[テスト](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/memdelivery/memdelivery_test.go)は、届けている最中に登録と解除を呼ぶ口で、これを確かめています。

## memlimit: 頻度と失敗の計数

「1時間に20回まで」を守るには、回数を数える場所が要ります。

[memlimit/memlimit.go の Allow](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/memlimit/memlimit.go#L46-L61)

```go
// Allow は、すべての単位が、上限に達していなければ、すべてに、1回数える。
func (l *Limiter) Allow(now time.Time, limits ...outport.Limit) bool {
	l.mu.Lock()
	defer l.mu.Unlock()
	for _, limit := range limits {
		l.dropOldRequests(limit.Key, limit.Window, now)
		if len(l.requests[limit.Key].times) >= limit.Max {
			return false
		}
	}
	for _, limit := range limits {
		times := l.requests[limit.Key].times
		l.requests[limit.Key] = requests{times: append(times, now), window: limit.Window}
	}
	return true
}
```

`time.Now()` も `20` も出てきません。時刻、期間、回数は、毎回ユースケースが渡します。上限は規則なので、アダプターには置きません([ADR-0014](../../../../ca-chat-app/blob/v0.1.0/docs/adr/0014-conditional-write-placement.md)「決定」)。

では、なぜ比較(`>= limit.Max`)がここにあるのでしょうか。規則の判定はユースケースに置く、というのが原則でした。

「まだ上限でないことを確かめる」と「1回数える」の間に別の要求が割り込むと、上限を超えて通してしまいます。割り込まれずに行えるのは、数を持っている場所だけです。そこで、**渡された値との比較に限って**アダプターに許しています(ADR-0014「理由」)。

繰り返しが2つあるのも、約束のためです。登録の申し込みには、送信元ごとと、連絡先ごとの2つの上限があります。どちらかに達していれば、どちらにも数えません。1つの繰り返しで確かめながら数えると、2つ目で断ったときに、1つ目だけが増えます。

数えた記録は、サーバーを再起動すると消えます。[ADR-0015](../../../../ca-chat-app/blob/v0.1.0/docs/adr/0015-rate-and-failure-count-storage.md) は、これを受け入れました。再起動は試行する人が起こせるものではなく、データベースに置くと、登録していない人のメールアドレスに関する情報まで保管とバックアップに残るためです。

## secrethash: パスワードの計算

パスワードを保管できる形に計算し、照合します。

[secrethash/secrethash.go の Verify](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/secrethash/secrethash.go#L73-L90)

```go
// Verify は、stored が持つ条件で計算して、比べる。stored が、ゼロ値の場合も、Hash と同じ条件の計算を、1回行う。
func (h *Hasher) Verify(ctx context.Context, stored domain.StoredSecret, secret string) (bool, error) {
	if stored == (domain.StoredSecret{}) {
		absent := hashed{memory: memoryKiB, time: iterations, threads: threads, salt: make([]byte, saltBytes)}
		_, err := h.compute(ctx, secret, absent, keyBytes)
		return false, err
	}
	v, err := decode(stored.String())
	if err != nil {
		return false, err
	}
	key, err := h.compute(ctx, secret, v, uint32(len(v.key)))
	if err != nil {
		return false, err
	}
	// 比較にかかる時間が、値の内容に依らない手段を使う。
	return subtle.ConstantTimeCompare(key, v.key) == 1, nil
}
```

パスワードの計算は「規則」に見えますが、ドメインにはありません。ドメインとユースケースは、外部のライブラリを使えない決まりだからです([ADR-0009](../../../../ca-chat-app/blob/v0.1.0/docs/adr/0009-secret-storage-and-verification.md)「決定」)。長さの規則(15〜128文字)は、ライブラリが要らないのでドメインにあります。

計算した結果は `domain.StoredSecret` に包んで返します。ユースケースはこれを保管のポートへ渡すだけで、中身を読みません。中身が `$argon2id$…` という文字列であることは、このパッケージだけが知っています。

最初の `if` は、保管した値がない場合です。利用者がいないと分かっていても、同じ重さの計算を1回行います。ここを省くと、応答の速さで登録の有無が分かります。ユースケースは「いない」を特別扱いせず、ゼロ値を渡せば済みます。

1回の計算に 19 MiB のメモリを使うので、同時に行う数を4つに限っています。この数は計算の方式に付いてくる事情なので、ユースケースには見せず、アダプターの中に置いています。Argon2id の詳細は[パスワードの保管](../04-security/01-password-storage.md)で扱います。

## smtpnotice: メールの送信

ユースケースが渡すのは、案内の種類、宛先、言語、リンク、期限、時刻です。件名と本文は、このアダプターが作ります。

[smtpnotice/smtpnotice.go の SendReset](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/smtpnotice/smtpnotice.go#L63-L66)

```go
// SendReset は、再設定の案内を、lang の言語で送る。
func (n *Notifier) SendReset(ctx context.Context, sentAt time.Time, to domain.Contact, lang domain.Language, link string, expiresAt time.Time) error {
	return n.send(ctx, sentAt, to, resetSubject.in(lang), resetText(lang, link, expiresAt))
}
```

[smtpnotice/texts.go の localized](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/smtpnotice/texts.go#L12-L22)

```go
// localized は、2つの言語の文の組。値は、項目の名前を付けずに、日本語、英語の順に、位置で与える。
// 一方を欠くと、コンパイルが失敗する。名前を付けて与えると、欠けても、コンパイルが通る。
type localized struct{ ja, en string }

// in は、lang の文を返す。言語から、文を選ぶ記述は、ここだけに置く。
func (l localized) in(lang domain.Language) string {
	if lang == domain.Japanese() {
		return l.ja
	}
	return l.en
}
```

文面がアダプターにあるのは、「何を知らせるか」と「どう書くか」を分けるためです([ADR-0013](../../../../ca-chat-app/blob/v0.1.0/docs/adr/0013-notice-delivery.md)「理由」)。文言を直しても、ユースケースは変わりません。

`localized{"日本語", "English"}` のように位置で値を並べるので、片方を忘れるとコンパイルが失敗します。Go では、項目の名前を付けない書き方をすると、すべての項目を並べる必要があります([Go の言語仕様「Composite literals」](https://go.dev/ref/spec#Composite_literals)。2027-01-01 に確認)。

### 元のエラーを、あえて捨てる

Go では、`%w` で元のエラーを包んで返すのがふつうです。このアダプターは包みません。

[smtpnotice/smtpnotice.go の deliver の一部](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/smtpnotice/smtpnotice.go#L109-L114)

```go
	if err := client.Mail(n.from); err != nil {
		return errSender
	}
	if err := client.Rcpt(to); err != nil {
		return errRcpt
	}
```

`err` を調べますが、返すのは自分で定めた `errSender` や `errRcpt` です。`net/smtp` のエラーはメールサーバーの応答の文面を持ち、そこに宛先が含まれることがあります。失敗の文面は記録に出るので、包むとメールアドレスが記録に残る恐れがあります(ADR-0013「帰結」)。

どの段階で失敗したかは残り、応答の文面は失われます。調べやすさより、記録に個人の情報を出さないことを優先した形です(解釈)。

### 送れなかったときを、決めない

`Notifier` の約束は「送り終えてから戻る。送れなければエラーを返す」だけです。同じエラーでも、登録の申し込みでは失敗として応答し、再設定の申し込みでは記録だけして成功で応答します。この違いは[ユースケース](05-usecase.md#応答の後も続ける処理)にあり、アダプターは知りません。

## eventlog: 出来事の記録

[eventlog/eventlog.go の Record](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/eventlog/eventlog.go#L25-L42)

```go
// Record は、出来事を、1行で出力する。時刻は、出来事の時刻とする。ない項目は、出力しない。
func (l *Log) Record(event outport.Event) {
	record := slog.NewRecord(event.At, level(event.Kind), string(event.Kind), 0)
	add := func(key, value string) {
		if value != "" {
			record.AddAttrs(slog.String(key, value))
		}
	}
	add("operation", event.Operation)
	add("source", event.Source)
	add("actor", string(event.Actor))
	add("subject", string(event.Subject))
	if event.Err != nil {
		add("error", event.Err.Error())
	}
	// 記録に書けないことを、伝える先はない。
	_ = l.handler.Handle(context.Background(), record)
}
```

受け取った項目を、1行の文字にするだけです。時刻も、出来事の時刻(`event.At`)を使います。

`log/slog` は標準ライブラリなので、ユースケースから直接呼ぶこともできそうです。出力ポートを通すのには、次の効果があります(解釈)。

- ユースケースのテストが「ログインの失敗を記録したか」を、文字列ではなく `outport.Event` の値で確かめられる
- 記録する項目が `Event` の型に限られる。本文や連絡先の項目がないので、うっかり記録に出す誤りが起きにくい

記録の重さ(`INFO`、`WARN`、`ERROR`)はアダプターが種類から決めます。重さはログの道具の言葉で、仕様にはないためです(解釈)。

`Record` はエラーを返しません。記録に失敗しても、それを伝える先がないためです。

## 差し替えると、どこが変わるか

Clean Architecture の利点として、よく「外側を差し替えられる」ことが挙がります。実際にどこまで変わるかは、ポートの形によって違います。

| 変えること | 変わる場所 | ポートとユースケース |
|---|---|---|
| メールの文言を直す | `smtpnotice/texts.go` | 変わらない |
| パスワードの計算を重くする | `secrethash` の定数 | 変わらない。古い値も、値が持つ条件で照合できる |
| 記録を JSON で出す | `eventlog` | 変わらない |
| メールを、SMTP 以外の手段で送る | 新しいアダプター、起動点、検査の設定 | 変わらない見込み |
| 配信の宛先を、複数のサーバーで共有する | 新しいアダプター、`app`、検査の設定 | 変わらない見込み([ADR-0005](../../../../ca-chat-app/blob/v0.1.0/docs/adr/0005-delivery-destination-registry.md)「理由」) |
| 計数を、複数のサーバーで共有する | 新しいアダプター、`app`、検査の設定 | **変わる** |

最後の行に注目してください。`Limiter` の操作は、`ctx` を受け取らず、エラーも返しません。

[outport/outport.go の Limiter の一部](../../../../ca-chat-app/blob/v0.1.0/server/internal/outport/outport.go#L312-L315)

```go
	// Allow は、すべての単位について、直前の Window のうちに数えた数が、Max より少なければ、すべてに、1回数えて、
	// true を返す。どれかが、達していれば、どれにも数えずに、false を返す(CMN-11)。
	// 数えた時点から、Window ちょうどが過ぎたものは、数に入れない。
	Allow(now time.Time, limits ...Limit) (allowed bool)
```

メモリの中で数えるなら、待つことも失敗することもないからです。ネットワークの向こうで数えると、どちらも起こります。`ctx` と `error` を加え、呼ぶユースケースも直すことになります。

これは見落としではありません。ADR-0015 は、**加えるのは差し替える時とし、先には持たせない**と決めています。起こらない失敗を返せる形にすると、すべてのユースケースに、通ることのない分岐が増えます(解釈)。

`Delivery` も、`ctx` とエラーを持ちません。こちらは、もともと「呼び出した側を待たせない」約束です。届かなくても送信は成功なので、失敗を返す必要がありません。差し替えたアダプターの中で、裏側の処理として送ることになります(解釈)。

ポートは、どんな実装にも合う万能の形ではありません。**今ある手順が必要とすることを、そのまま書いた形**です。

## なぜこうしたか

| 採らなかった案 | 理由 | 出所 |
|---|---|---|
| 配信のために、サーバーの間の仲介の仕組みを今から置く | 台数を増やす仕組みの先回りになる | ADR-0005「検討した代替案」 |
| 計数を PostgreSQL に置く | 登録していない人の情報が、保管データとバックアップに入る。要求のたびに書き込みが増える | ADR-0015「検討した代替案」 |
| サーバーの手前の中継で、頻度を制限する | 利用者や連絡先ごとに数えられない。判定の順も、仕様が定めている | 同上 |
| bcrypt を使う | 入力が72バイトまでで、128文字のパスワードを扱えない | ADR-0009「検討した代替案」 |
| メールの代わりに、サーバーの記録にリンクを出す | 連絡先と資格を、記録に残すことになる | ADR-0013「検討した代替案」 |
| メールのアダプターが、受け取ってすぐ戻り、後で送る | 失敗の記録をアダプターが行うことになる。登録の申し込みとの約束も分かれる | 同上 |

## つまずきやすい点

- **`memdelivery` の `Terminate` は、接続を閉じない。** 口を登録から除き、終わりを伝えるだけです。接続を閉じるのは `httpapi` です。
- **`memlimit` の `Purge` は、上限の判定に要らない。** `Allow` も `CountAttempt` も、期間を過ぎた記録を自分で除くか、数え直します。`Purge` は、二度と来ない相手の記録をメモリに残さないためのものです。
- **`secrethash` の待ちは、`ctx` で終わる。** 空きを待つ間に要求が中断されると、計算せずにエラーを返します。計算を始めた後は、途中で止まりません。
- **メモリに持つのは、同じ値を使い続けるから成り立つ。** `memdelivery.New()` を2回呼ぶと、互いに見えない2つの登録先ができます。1つだけ作って配るのは[組み立て](09-composition-root.md)の仕事です。

## 確認問題

**問1.** `memdelivery` の `Deliver` を短くするため、`defer r.mu.Unlock()` を使い、ロックを持ったまま `sink.Deliver` を呼ぶようにしました。今の `httpapi` の口では問題が起きません。なぜ避けるべきですか。

<details>
<summary>答え</summary>

口の中から `Register` か、登録を解除する関数が呼ばれると、ロックを待ったまま止まります。今の口がそうしないのは、別の層のたまたまの事情です。

また、口が遅ければ、その間はほかの人への配信も、新しい接続の登録も待たされます。

</details>

**問2.** 頻度の上限を、1時間に20回から30回に変えます。`memlimit` のどこを直しますか。

<details>
<summary>答え</summary>

`memlimit` は直しません。回数はユースケースの定数で、`outport.Limit` の `Max` として渡されます。

仕様も上限を定めているので、仕様とユースケースのテストを合わせて直します。

</details>

**問3.** メールを、HTTP の API を持つ外部のサービスから送ることにしました。新しいアダプターを書くほかに、何が要りますか。

<details>
<summary>答え</summary>

- 起動点(`cmd/server`)で、`smtpnotice.New` の代わりに新しいアダプターを作る。起動時の指定も変わる
- go-arch-lint の設定に、新しいパッケージを割り当てる
- `net/http` を使うなら、depguard の設定で許す。今は `httpapi` と組み立てにしか許していない

`usecase` と `outport` は変わりません。

ただし、ca-chat-app では、コードの前に決めることがあります。外部のサービスを加えるときは、実装の前に ADR で判断します。企画書の PRV-3 は、手続きのメールを外部へ送ることを例外として認めていますが、送る内容を、宛先と手続きに必要なものに限っています。

</details>

## 次に読む資料

[組み立て](09-composition-root.md)
