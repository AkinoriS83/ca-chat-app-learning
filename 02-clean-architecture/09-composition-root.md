# 組み立て

## この資料で分かること

- 部品を作ってつなぐ仕事を、なぜ1つの層に集めるのか
- `app.New` と起動点(`cmd/server`)が、何を分担しているか
- 道具を使わずに、手で依存を注入する書き方と、その落とし穴
- サーバーが起動し、止まるときの順と、その理由

先に読む資料: [そのほかの出力側のアダプター](08-outbound-adapters-others.md)

## すべてを知っている、ただ1つの場所

ここまでの層は、互いをほとんど知りませんでした。ユースケースは `pgstore` を知らず、ハンドラーはユースケースを知りません。誰かが実物を作り、つながなければ、プログラムは動きません。

その役割を持つのが組み立ての層です。一般に Composition Root と呼ばれます。置いてあるものは3つです。

| パッケージ | 役割 |
|---|---|
| [app](../../../../ca-chat-app/tree/v0.1.0/server/internal/app) | 部品をつなぐ関数 `New` |
| [cmd/server](../../../../ca-chat-app/tree/v0.1.0/server/cmd/server) | 起動点。指定を読み、保管先を開き、`app.New` を呼び、待ち受ける |
| [apptest](../../../../ca-chat-app/tree/v0.1.0/server/internal/apptest) | ハンドラーから保管までを通すテスト。成果物には入らない |

組み立ては多くの層を `import` します。依存規則の例外に見えますが、ADR-0001 は「最も外側の層」として扱っています([ADR-0001](../../../../ca-chat-app/blob/v0.1.0/docs/adr/0001-server-implementation-and-layers.md)「開発者の確認が要る点」)。最も外側なので、すべてを知っていても、矢印は内側にしか向きません。

その代わり、**つなぐ以外のことを書きません**。多くの層を `import` できるので、ここに判定や要求の処理を書いても、`import` の検査では見つかりません。レビューで確かめます(ADR-0001「帰結」)。

## app.New: 部品をつなぐ

[app/app.go の New の前半](../../../../ca-chat-app/blob/v0.1.0/server/internal/app/app.go#L57-L66)

```go
func New(cfg Config) (handler http.Handler, closeStreams func(), runPurge func(ctx context.Context), waitDetached func()) {
	var (
		delivery outport.Delivery     = memdelivery.New()
		hasher   outport.SecretHasher = secrethash.New()
		limiter  outport.Limiter      = memlimit.New()
		log      outport.EventLog     = eventlog.New(cfg.Log)
	)
	// 時刻には、標準の時計を、資格には、暗号に使える乱数を使う。
	now, random := time.Now, rand.Reader
	detached := &usecase.Detached{}
```

4つのアダプターを作り、出力ポートの型の変数で受けています。`delivery` の型は `*memdelivery.Registry` ではなく `outport.Delivery` です。この後の行からは、ポートにある操作しか見えません。

続けて、ユースケースを作ってハンドラーに渡します。

[app/app.go のユースケースの生成](../../../../ca-chat-app/blob/v0.1.0/server/internal/app/app.go#L68-L94)

```go
	h := httpapi.New(httpapi.Config{
		ApplyRegistration:      usecase.NewApplyRegistration(cfg.Accounts, cfg.Notifier, limiter, log, now, random, cfg.AppURL),
		// …(略)
		Login:                  usecase.NewLogin(cfg.Accounts, cfg.Sessions, hasher, limiter, delivery, log, now, random),
		Logout:                 usecase.NewLogout(cfg.Sessions, delivery, log, now),
		// …(略)
		Subscribe:              usecase.NewSubscribe(cfg.Sessions, delivery, log, now),
		StaticDir:              cfg.StaticDir,
		AllowedHost:            cfg.AllowedHost,
		Log:                    cfg.Log,
	})
	purger := schedule.NewPurger(schedule.Config{
		PurgeExpired: usecase.NewPurgeExpired(cfg.Accounts, cfg.Sessions, limiter, log, now),
		Interval:     purgeInterval,
	})
	return h, h.Close, purger.Run, detached.Wait
```

注入は、関数の引数に値を渡すだけです。特別な仕組みはありません。`usecase.NewLogin(…)` の引数を見れば、ログインが何に頼っているかが全部分かります。

型の変化を追うと、次のようになります。

```mermaid
flowchart LR
  M["memdelivery.New()"] -->|"outport.Delivery<br>として"| U["usecase.NewLogin"]
  S["pgstore の Store"] -->|"outport.Accounts、<br>Sessions として"| U
  U -->|"inport.Login<br>として"| H["httpapi.Config"]
```

どの部品も、渡された先では**ポートの型**になります。実物の型を知っているのは、組み立てだけです。

### 1つだけ作り、同じものを配る

`delivery` という変数は1つだけです。それを `Login`、`Logout`、`SendMessage`、`Subscribe` などに渡しています。

これは大事な点です。`Subscribe` が口を登録した先と、`Logout` が終わらせる先は、同じものでなければなりません。もし `NewLogout` に別の `memdelivery.New()` を渡すと、コンパイルは通り、ログアウトしても接続が閉じなくなります。`limiter` と `detached` も同じです。

何を共有し、何を別々に作るか。それを決めるのも組み立ての仕事です。

### 道具を使わない理由

依存の注入には、自動でつなぐ道具もあります。ca-chat-app は使いません。依存物は、軽量で用途を絞ったものにする方針のためです(ADR-0001)。

手で書くと、つなぎ方がふつうの Go のコードとして読めます。ユースケースの引数が増えて渡し忘れれば、コンパイラーが教えます(解釈)。

ただし、**コンパイラーが見逃す書き忘れ**が1つあります。`httpapi.Config` のように項目の名前を付けて書く構造体は、項目を省いてもコンパイルが通ります。省いた項目はゼロ値、つまり `nil` になります([Go の言語仕様「Composite literals」](https://go.dev/ref/spec#Composite_literals)。2027-01-01 に確認)。`Login:` の行を忘れると、起動はできて、最初のログインの要求で失敗します。`Config` のコメントに「すべて、指定する」とあるのは、このためです(解釈)。

それでも構造体を使うのは、17の入力ポートを引数で並べると、読みにくいためです(解釈)。構造の検査との相性もあります。入力ポートを関数の引数で直接受け取る形にすると、go-arch-lint の注入の検査が止めた、という記録が残っています(観察記録 [O-16](../../../../ca-chat-app/blob/v0.1.0/docs/observations.md#o-16))。`schedule` が `Config` を受け取るのも、この経緯によります。

## 起動点との分担

`app.New` は、残りの部品を引数で受け取ります。

[app/app.go の Config](../../../../ca-chat-app/blob/v0.1.0/server/internal/app/app.go#L29-L49)

```go
// Config は、つなぐ部品と、指定。すべて、指定する。
//
// 出力側のアダプターは、出力ポートの型で受ける。
type Config struct {
	// Accounts は、利用者と、申し込み(登録、再設定、連絡先の変更)を保管する部品。
	Accounts outport.Accounts
	// …(略)
	// Notifier は、連絡先へ、案内を送る部品。
	Notifier outport.Notifier
	// …(略)
	// Log は、記録の書き込み先。複数の部品が、同時に書き込む。
	Log io.Writer
}
```

どの部品をどちらが作るかには、基準があります([アーキテクチャ概要](../../../../ca-chat-app/blob/v0.1.0/docs/architecture.md)「サーバーの層と、パッケージ」)。

| 作る場所 | 部品 | 理由 |
|---|---|---|
| 起動点 | `pgstore`、`smtpnotice` | 接続先など、起動時の指定が要る |
| `app.New` | `memdelivery`、`memlimit`、`secrethash`、`eventlog`、すべてのユースケース、`httpapi`、`schedule` | 指定が要らないか、受け取った値だけで作れる |

`app` は、`pgstore` も `smtpnotice` も `import` できません。go-arch-lint の設定が止めます。

分けたことで、**本番とテストが同じつなぎ方を通ります**。

```mermaid
flowchart TD
  M["cmd/server"] -->|"PostgreSQL と<br>SMTP を渡す"| N["app.New"]
  T["apptest"] -->|"テスト用の<br>PostgreSQL と<br>偽のメールを渡す"| N
  N --> H["同じハンドラーと<br>ユースケース"]
```

`apptest` が独自につないでいたら、上で見た「別の `memdelivery` を渡す」誤りが成果物にだけあっても、テストは通ってしまいます。

起動点が部品を渡す箇所は、[考え方の資料](01-concepts.md#誰が両者をつなぐのか)で見ました。`Accounts`、`Sessions`、`Messages` に同じ `store` を3回渡しています。

## 起動の順

起動点の `serve` が、順に行います。

1. パスワードをファイルから読む。
2. 保管先を開く。つながることを確かめ、表がなければ作る。
3. `app.New` で部品をつなぐ。
4. 期限を過ぎたものを消す処理を、並行に始める。
5. HTTP の待ち受けを始める。

保管先を開けなければ、待ち受けを始める前に終わります。要求を受け付けてから「データベースにつながらない」と気付くことはありません。

`app.New` は関数を4つ返します。自分では何も動かしません。

| 返すもの | 起動点の使い方 |
|---|---|
| `handler` | HTTP のサーバーに渡す |
| `closeStreams` | 止まる時に呼ぶ |
| `runPurge` | 並行に動かす |
| `waitDetached` | 止まる時に呼ぶ |

いつ動かし、いつ止めるかを起動点に任せているので、`apptest` は、消す処理を動かさずにハンドラーだけを使えます。

## 停止の順

Ctrl+C や `docker compose stop` の合図を受けると、`ctx` が終わります。合図を文脈に変えるのは `signal.NotifyContext` です([os/signal「NotifyContext」](https://pkg.go.dev/os/signal#NotifyContext)。2027-01-01 に確認)。

[cmd/server/main.go の停止](../../../../ca-chat-app/blob/v0.1.0/server/cmd/server/main.go#L100-L112)

```go
	// 受け付けをやめ、処理の途中の要求を待ってから、配信の接続を閉じる。続けて、切り離した処理の終わりを待つ。
	// 保管先は、最後に閉じる。
	log.Info("終了の合図を、受けた")
	shutdownCtx, cancel := context.WithTimeout(context.Background(), shutdownTimeout)
	defer cancel()
	err = server.Shutdown(shutdownCtx)
	closeStreams()
	waitDetached()
	if err != nil {
		return fmt.Errorf("待ち受けを、止められなかった: %w", err)
	}
	return nil
}
```

```mermaid
flowchart TD
  A["合図を受ける"] --> B["1. Shutdown<br>新しい要求を断り<br>処理中の要求を<br>待つ"]
  B --> C["2. closeStreams<br>配信の接続に<br>終わりを合図する"]
  C --> D["3. waitDetached<br>送信中のメールを<br>待つ"]
  D --> E["4. 消す処理の<br>終わりを待つ"]
  E --> F["5. 保管先を閉じる"]
```

原則は1つです。**使う側を先に止め、使われる側を後に閉じる。** 保管先を先に閉じると、処理中の要求が途中で失敗します。

順を1つずつ見ます。

**1. `Shutdown` は、WebSocket を待たない。** `Shutdown` は処理中の要求が終わるのを待ちますが、WebSocket のように HTTP から切り替わった接続は、閉じも待ちもしません。公式の文書は、呼ぶ側が別に知らせるよう求めています([net/http「Server.Shutdown」](https://pkg.go.dev/net/http#Server.Shutdown)。2027-01-01 に確認)。2の手順が要るのは、このためです。

**2. `closeStreams` は、合図を送るだけ。** 接続が閉じ終わるのは待ちません。このとき、ログインの終わりを示す符号は付けません。サーバーが止まっただけで、ログイン状態は有効なままだからです。

**3. 切り離した処理は、`Shutdown` からは見えない。** 応答を返した後のメールの送信は、HTTP のサーバーから見れば終わった要求です。待たずに終わると、メールが途中で失われます。1より後なのは、新しい要求が来なくなってから待つためです(解釈)。待つ時間は、メールの送信の期限(5秒)で抑えられます。

**4と5は、`defer` が行う。** 上の引用には出てきません。`serve` の前半に書いてあります。

[cmd/server/main.go の保管先と、消す処理](../../../../ca-chat-app/blob/v0.1.0/server/cmd/server/main.go#L60-L86)

```go
	store, err := pgstore.Open(ctx, opts.pgURL, password)
	if err != nil {
		return err
	}
	defer func() { _ = store.Close() }()

	// …(略)
	// 期限を過ぎたものを、時間で消す。どの終わり方でも、終わるのを待ってから、保管先を閉じる。
	purgeCtx, stopPurge := context.WithCancel(ctx)
	purged := make(chan struct{})
	go func() {
		defer close(purged)
		runPurge(purgeCtx)
	}()
	defer func() {
		stopPurge()
		<-purged
	}()
```

`defer` は、書いた順と逆に実行されます([Go の言語仕様「Defer statements」](https://go.dev/ref/spec#Defer_statements)。2027-01-01 に確認)。先に書いた `store.Close()` が後、後に書いた「消す処理を待つ」が先です。**開いた順と逆に閉じる**形が、自然にできます。待ち受けに失敗して途中で `return` した場合も、同じ順で閉じます。

`Shutdown` が時間切れでエラーになっても、2と3は行ってから戻ります。エラーをすぐに返していないのは、そのためです。

なお、停止の手順を通す自動テストはありません。ADR-0013 は、切り離した処理を待つことを、コードを読んで確かめただけで、動かしては確かめていないと記しています([ADR-0013](../../../../ca-chat-app/blob/v0.1.0/docs/adr/0013-notice-delivery.md)「確かめたこと、確かめていないこと」)。

## 起動時の指定

指定は、環境変数ではなくコマンドの引数で受けます([options.go](../../../../ca-chat-app/blob/v0.1.0/server/cmd/server/options.go))。足りないものがあれば、理由を示して起動しません。

指定を読むのは起動点だけです。ユースケースもアダプターも、引数や環境変数を直接読みません。必要な値は、作られる時に渡されます。そのため、どの部品が何の設定に頼っているかが、つなぎ方を見れば分かります(解釈)。

パスワードは、引数に書かずにファイルから読みます。引数で渡すのは、ファイルの場所だけです。

## なぜこうしたか

| 採らなかった案 | 理由 | 出所 |
|---|---|---|
| 部品の組み立てを、自動で行う道具を使う | 依存物は、軽量で用途を絞ったものにする | ADR-0001「決定」 |
| 時計や乱数を、出力ポートにする | 関数と `io.Reader` で受け取れば足りる | [アーキテクチャ概要](../../../../ca-chat-app/blob/v0.1.0/docs/architecture.md)「境界要素と、決まり」 |
| 期限を過ぎたものを消す処理を、起動点に書く | 組み立てに処理を書かない、という決まりに触れる | 観察記録 [O-10](../../../../ca-chat-app/blob/v0.1.0/docs/observations.md#o-10) |

## つまずきやすい点

- **`app` は、アプリ全体ではない。** つなぐ関数が1つあるだけです。操作を探すなら `usecase` を見ます。
- **`store` を3回渡すのは、重複ではない。** 1つの値を、3つの違うポートとして渡しています。`app.New` は、3つが同じものであることを知りません。
- **`defer` は、`serve` が戻る時に動く。** `os.Exit` は `defer` を実行しません([os「Exit」](https://pkg.go.dev/os#Exit)。2027-01-01 に確認)。`main` が `os.Exit(run(…))` の1行だけなのは、後始末をすべて `run` の中で終えるためです(解釈)。
- **組み立ての `import` も、自由ではない。** ADR-0001 は「すべて」を許していますが、設定では必要なものだけを挙げています。アダプターを加えたら、設定にも書き足します。

## 確認問題

**問1.** `EditProfile` に、表示名の変更をメールで知らせる機能を加えるため、`NewEditProfile` の引数に `outport.Notifier` を加えました。組み立てはどう変わりますか。起動点は変わりますか。

<details>
<summary>答え</summary>

`app.New` の `usecase.NewEditProfile(…)` に `cfg.Notifier` を加えます。忘れると、引数が足りないのでコンパイルが失敗します。

起動点は変わりません。`Notifier` は、すでに `app.Config` で受け取っています。

既存の案内で足りなければ、`Notifier` の操作と `smtpnotice` の実装は別に要ります。

</details>

**問2.** `app.New` の中で `pgstore.Open` を呼べば、起動点が短くなりそうです。何が困りますか。

<details>
<summary>答え</summary>

`app` は `pgstore` を `import` できないので、検査が止めます。

許したとしても、`app.New` が接続先とパスワードを受け取り、失敗を返し、閉じる責任も持つことになります。つなぐだけの関数ではなくなります。保管先を別の実装に替えて渡すこともできなくなります。

</details>

**問3.** 停止の手順で、`store.Close()` を `server.Shutdown(…)` の前に移しました。何が起こりますか。

<details>
<summary>答え</summary>

処理中の要求が、データベースを使おうとして失敗します。まだ待ち受けているので、新しく届いた要求も失敗します。利用者には 500 が返ります。

期限を過ぎたものを消す処理が動いていれば、それも失敗として記録されます。

</details>

## 次に読む資料

`02-clean-architecture/10-follow-a-request.md`(準備中)
