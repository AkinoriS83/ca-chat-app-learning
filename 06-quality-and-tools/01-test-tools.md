# テストの道具

## この資料で分かること

- 3つのテストの道具(`go test`、Vitest、Playwright)の受け持ち
- 並行の誤りを見つける `-race` の働きと、限界
- HTTP、時計、ブラウザを、テストの中でどう扱うか
- 待ち時間に頼らずに、落ちにくいテストを書く方法

先に読む資料: [層ごとのテスト](../02-clean-architecture/12-testing-by-layer.md)

何を偽の実装に替えるか、という考え方は、先の資料で扱いました。ここでは道具の使い方を見ます。

## 3つの道具の分担

| 道具 | 対象 | 数 | 時間の目安 |
|---|---|---|---|
| `go test` | サーバー。層ごとと、`apptest` | 13のパッケージ | 約46秒(`-race` 付き) |
| Vitest | クライアントの `state/` と日時の表記 | 311件 | 1秒未満 |
| Playwright | 画面からデータベースまで | 1件 | 約3秒 |

時間は、`v0.1.0` の写しで `make` のターゲットを1回動かした値です(2027-01-02)。サーバーの46秒には、コンパイルも入っています。

下の行ほど広い範囲を通し、数は少なくなります。E2E テストを1つの流れに絞ることは、[ADR-0006](../../../../ca-chat-app/blob/v0.1.0/docs/adr/0006-check-and-test-tools.md)「決定」が定めています。

テストのためのライブラリは、ほとんど足していません。サーバーは Go の標準の仕組みだけです。クライアントにも、偽の実装を作るライブラリや、画面の部品をテストする道具は入れていません(同上)。

## go test

Go では、`_test.go` で終わるファイルの、`Test` で始まる関数がテストです。特別な設定は要りません。

### 補助の関数を、3つの道具で支える

このコードのテストには、次の3つが何度も出てきます。

[pgstore/helpers_test.go の openTestStore](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/pgstore/helpers_test.go#L21-L39)

```go
// openTestStore は、保管先を開く。
func openTestStore(t *testing.T) *Store {
	t.Helper()
	url := os.Getenv("CHAT_TEST_PG_URL")
	file := os.Getenv("CHAT_TEST_PG_PASSWORD_FILE")
	if url == "" || file == "" {
		t.Fatal("CHAT_TEST_PG_URL と、CHAT_TEST_PG_PASSWORD_FILE が、指定されていない。make server-test で実行する")
	}
	raw, err := os.ReadFile(file)
	if err != nil {
		t.Fatalf("パスワードのファイルを、読めない: %v", err)
	}
	s, err := Open(ctx, url, strings.TrimRight(string(raw), "\r\n"))
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { _ = s.Close() })
	return s
}
```

| 書き方 | 働き |
|---|---|
| `t.Helper()` | この関数を「補助」と印付ける。落ちたとき、補助の中ではなく、**呼んだ側**の行が表示される |
| `t.Fatal(…)` | 失敗を記録し、そのテストをここで終える。続きを動かしたいときは `t.Error(…)` |
| `t.Cleanup(…)` | テストの終わりに行う後始末を登録する。**後から登録したものが、先に動く** |

出所は [testing の文書](https://pkg.go.dev/testing)です(2027-01-02 に確認)。

環境変数がないとき、飛ばさずに失敗させている点にも注目してください。飛ばす(`t.Skip`)と、データベースのテストが1件も動いていないのに「成功」と表示されます。

### HTTP を、2つの深さで試す

標準ライブラリの `net/http/httptest` には、入口が2つあります。

**通信をせずに、ハンドラーを直接呼ぶ。**

[httpapi/fakes_test.go の request と do](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/httpapi/fakes_test.go#L389-L415)

```go
// request は、要求を作る。宛てた名前は、受け付ける名前であり、固定のヘッダーを添える。
func request(method, target, body string) *http.Request {
	var reader io.Reader
	if body != "" {
		reader = strings.NewReader(body)
	}
	r := httptest.NewRequest(method, target, reader)
	r.Host = testHost
	r.Header.Set("X-Chat-Client", "1")
	return r
}
// …(略)
// do は、要求を、ハンドラーに渡して、応答を返す。
func (f *fixture) do(r *http.Request) *httptest.ResponseRecorder {
	rec := httptest.NewRecorder()
	f.handler.ServeHTTP(rec, r)
	return rec
}
```

`NewRecorder` は、応答を覚えておくだけの `http.ResponseWriter` です。ハンドラーはふつうの関数として呼ばれるので、ポートも接続も要りません。状態コードと本体を確かめるだけなら、これで足ります。

**本当に待ち受ける。**

[httpapi/stream_test.go の serve](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/httpapi/stream_test.go#L18-L26)

```go
// serve は、ハンドラーを、テストのためのサーバーで、待ち受ける。
func (f *fixture) serve(t *testing.T) *httptest.Server {
	t.Helper()
	srv := httptest.NewServer(f.handler)
	t.Cleanup(srv.Close)
	// 配信の接続を、先に閉じさせる(後から登録した処理が、先に動く)。
	t.Cleanup(f.handler.Close)
	return srv
}
```

WebSocket は、HTTP の接続を途中で切り替えます。接続そのものが要るので、`NewServer` で自分の機械の中に本物のサーバーを立てます。

後始末の順を見てください。先に動くのは、後から登録した `f.handler.Close` です。配信の接続を閉じてから、サーバーを止めます。WebSocket に切り替えた接続は `net/http` の管理から外れるので、ハンドラーの側で閉じます。本番の[停止の順](../02-clean-architecture/09-composition-root.md#停止の順)と同じ考え方です。

Go 1.27 には、後始末まで行う `NewTestServer` が加わりました。公式の文書は、ほとんどのテストにこちらを勧めています([net/http/httptest](https://pkg.go.dev/net/http/httptest#Server)。2027-01-02 に確認)。ca-chat-app は `NewServer` を使っています。

### 前の結果を使わない: -count=1

`go test` は、コードもテストも変わっていなければ、前の成功をそのまま表示します。

```text
ok  	github.com/AkinoriS83/ca-chat-app/server/internal/domain	0.005s
ok  	github.com/AkinoriS83/ca-chat-app/server/internal/domain	(cached)
```

2行目は、続けてもう1度実行した結果です。計算だけのテストなら、これで困りません。しかし、データベースが新しくなったことを、Go は知りません。そこで `make server-test` は `-count=1` を付けます。前の結果を使わせないための、公式に勧められている書き方です([cmd/go「Testing flags」](https://pkg.go.dev/cmd/go#hdr-Testing_flags)。2027-01-02 に確認)。

## -race: 並行の誤りを見つける

複数の goroutine が、順序を付けずに同じ変数へ触れ、そのうち1つでも書き込む誤りを[データ競合](../03-server/01-go-language.md#共有するものはロックで守る)と呼びます。たいていは正しく動いてしまうので、ふつうのテストでは見つかりません。

### 通ってしまう誤りを、入れてみる

配信の宛先を覚える `memdelivery` は、登録に番号を振ります。この2行を、ロックの**外**に出した写しを作りました。

<!-- 引用ではない -->
```go
// 説明のために書き換えた例です。
id := r.next
r.next++
r.mu.Lock()
defer r.mu.Unlock()
```

2つの登録が同時に来ると、同じ番号になり、片方の登録が消えることがあります。試すのは、次のテストです。

[memdelivery_test.go の TestConcurrentUse](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/memdelivery/memdelivery_test.go#L215-L239)

```go
// 登録、解除、配信、終わりを、同時に行える(-race で、並行の誤りを確かめる)。
func TestConcurrentUse(t *testing.T) {
	r := New()
	var wg sync.WaitGroup
	for i := 0; i < 8; i++ {
		wg.Add(1)
		go func() {
			defer wg.Done()
			for j := 0; j < 200; j++ {
				unregister := r.Register(alice, aliceSession1, &fakeSink{})
				r.Deliver([]domain.UserID{alice, bob}, conv, message(1))
				r.Terminate(aliceSession1)
				unregister()
			}
		}()
	}
	wg.Wait()

	sink := &fakeSink{}
	r.Register(alice, aliceSession1, sink)
	r.Deliver([]domain.UserID{alice}, conv, message(2))
	if got := sink.count(); got != 1 {
		t.Errorf("受け取った数が違う: got %d, want 1", got)
	}
}
```

| 実行 | 結果(2027-01-02) |
|---|---|
| `go test` を3回 | 3回とも `ok` |
| `go test -race` を1回 | 失敗。次の表示 |

```text
WARNING: DATA RACE
Read at 0x00c00011a220 by goroutine 18:
  …/memdelivery.(*Registry).Register()
      /src/internal/adapter/memdelivery/memdelivery.go:39 +0x88

Previous write at 0x00c00011a220 by goroutine 20:
  …/memdelivery.(*Registry).Register()
      /src/internal/adapter/memdelivery/memdelivery.go:40 +0xc4
```

読んだ行と、書いた行と、それぞれの goroutine が分かります。値がおかしくなったから気付いたのではありません。**順序の付いていない読み書きがあったこと**を、直接見つけています。

### 限界と、費用

- **動いた所しか見ません。** テストが通らない道の競合は、見つかりません。`TestConcurrentUse` のように、わざと同時に動かすテストが要ります。
- **競合でない誤りは、対象外です。** 各操作がロックで守られていても、操作と操作の間に割り込まれる誤りは残ります。データベースの中の割り込みも見えません([トランザクションとロック](../03-server/05-transactions-and-locking.md))。
- **遅くなります。** 公式の文書は、メモリが5〜10倍、時間が2〜20倍になるとしています([Data Race Detector](https://go.dev/doc/articles/race_detector)。2027-01-02 に確認)。ca-chat-app では、`apptest` が約12秒から約29秒になりました。
- **C コンパイラーが要ります**(同じ文書)。テスト用のコンテナが、小さな Alpine ではなく `golang:1.27.5-bookworm` なのは、これを含むためです。`compose.yaml` のコメントにもあります。

## Vitest: 時計を進める

クライアントには「応答を10秒待つ」という決まり(CMN-08)があります。本当に10秒待つテストは、書きたくありません。

[client/src/state/chat.test.ts の準備と後始末](../../../../ca-chat-app/blob/v0.1.0/client/src/state/chat.test.ts#L29-L37)

```ts
beforeEach(() => {
  vi.useFakeTimers();
  transport = new FakeTransport();
  chat = createChat({ transport, newSendId: sendIds(), me: alice, onLoginRequired: () => {} });
});

afterEach(() => {
  vi.useRealTimers();
});
```

`vi.useFakeTimers()` は、`setTimeout` や `Date` を偽物に替えます([Vitest「vi.useFakeTimers」](https://vitest.dev/api/vi.html#vi-usefaketimers)。2027-01-02 に確認)。以後、時計はテストが進めた分だけ進みます。

[client/src/state/chat.test.ts の、10秒の両側](../../../../ca-chat-app/blob/v0.1.0/client/src/state/chat.test.ts#L130-L147)

```ts
  it('応答は、10秒の直前までは、受け取る(CMN-08)', async () => {
    chat.find();
    await vi.advanceTimersByTimeAsync(9_999);
    expect(chat.getState().finding).toBe(true);
    last(transport.finds).response.reply(ok({ partner: bob, conversationId: null }));
    await settle();
    expect(chat.getState().findNotice).toBeNull();
    expect(conversation().partner).toEqual(bob);
  });

  it('10秒のうちに、応答が届かない場合は、完了できなかったことを示す。後に届いた応答で、表示を変えない(CMN-08)', async () => {
    chat.find();
    await vi.advanceTimersByTimeAsync(10_000);
    expect(chat.getState()).toMatchObject({ finding: false, findNotice: 'incomplete' });
    last(transport.finds).response.reply(ok({ partner: bob, conversationId: CONV }));
    await settle();
    expect(chat.getState()).toMatchObject({ conversation: null, findNotice: 'incomplete' });
  });
```

9,999ミリ秒では待ち続け、10,000ミリ秒であきらめます。**境目の両側**を、1ミリ秒の精度で確かめています。本物の時計では、機械が混んでいるだけで結果が変わります。

`advanceTimersByTimeAsync` の `Async` にも意味があります。時計を進めた結果は `Promise` を通って伝わるので、その処理が済むまで待つ必要があるのです。

サーバーは別の方法を採っています。時計を[外から受け取り](../02-clean-architecture/05-usecase.md#時計と乱数は外から受け取る)、テストは好きな時刻を渡します。道具に頼らない代わりに、時計の受け渡しがコードに現れます。クライアントは、ブラウザの `setTimeout` を直接使い、道具の側で替えています。

### 表を渡して、くり返す

[client/src/ui/texts/datetime.test.ts の日時の表記](../../../../ca-chat-app/blob/v0.1.0/client/src/ui/texts/datetime.test.ts#L10-L20)

```ts
  it.each([
    ['2026-12-29T14:05:00.000Z', '2026/12/29 14:05', 'Dec 29, 2026, 14:05'],
    // 1桁の月と日。分に満たない部分は、切り捨てる。
    ['2027-01-05T09:03:59.999Z', '2027/01/05 09:03', 'Jan 5, 2027, 09:03'],
    // 午前0時0分。
    ['2027-05-01T00:00:00.000Z', '2027/05/01 00:00', 'May 1, 2027, 00:00'],
  ])('%s を、それぞれの言語の形で示す', (dateTime, ja, en) => {
    vi.stubEnv('TZ', 'UTC');
    expect(formatJa(dateTime)).toBe(ja);
    expect(formatEn(dateTime)).toBe(en);
  });
```

`it.each` は、1行を1件のテストとして動かします。名前の `%s` には、最初の値が入ります。Go の[表を使ったテスト](../02-clean-architecture/12-testing-by-layer.md#ドメイン-値を渡して結果を見る)と同じ考え方です。

`vi.stubEnv('TZ', 'UTC')` は、時刻の基準を固定します。これがないと、日本の PC では通り、ほかの地域では落ちるテストになります。替えた値は、`afterEach` で元に戻します。

通信を替える `FakeTransport` は、[クライアントの分け方](../05-client/02-client-structure.md#テストはどこを確かめるか)で扱いました。

## Playwright: ブラウザを操作する

E2E テスト(end-to-end)は、利用者と同じように画面を操作します。サーバー、データベース、メールの受け口は、すべて本物です。

```mermaid
flowchart LR
  subgraph E["e2e のコンテナ"]
    T["テスト<br>Playwright"] --> B["Chromium"]
    B -->|"localhost:8080"| S["サーバー<br>成果物と同じ<br>実行ファイル"]
  end
  S --> P[("postgres-test")]
  S -->|"SMTP"| M["mail-test"]
  T -->|"HTTP で<br>メールを読む"| M
```

サーバーは、Playwright が起動します。

[e2e/playwright.config.ts の設定](../../../../ca-chat-app/blob/v0.1.0/e2e/playwright.config.ts#L16-L40)

```ts
export default defineConfig({
  testDir: './tests',
  forbidOnly: true,
  retries: 0,
  workers: 1,
  reporter: [['list']],
  timeout: 30_000,
  expect: { timeout: 5_000 },
  use: {
    baseURL: `http://${address}`,
    trace: 'off',
  },
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'] } }],
  webServer: {
    // 接続の指定と、パスワードのファイルの場所は、環境変数から、シェルが渡す。
    command:
      '/app/server -addr 127.0.0.1:8080 -pg-url "$CHAT_TEST_PG_URL" -pg-password-file "$CHAT_TEST_PG_PASSWORD_FILE"' +
      ' -static /app/dist -allowed-host localhost' +
      ` -smtp-addr "$CHAT_TEST_SMTP_ADDR" -mail-from no-reply@localhost -app-url http://${address}/`,
    url: `http://${address}/`,
    reuseExistingServer: false,
    stdout: 'pipe',
    stderr: 'pipe',
  },
});
```

- `webServer` は、命令を実行し、`url` が応答するまで待ってからテストを始めます。終わると止めます。
- `retries: 0` は、落ちたテストをやり直しません。やり直すと、たまに落ちる誤りが隠れます(解釈)。
- `forbidOnly: true` は、1件だけを動かす `test.only` の消し忘れを失敗にします。

### 2人の利用者を、2つのコンテキストで

[e2e/tests/messaging.spec.ts の openApp](../../../../ca-chat-app/blob/v0.1.0/e2e/tests/messaging.spec.ts#L60-L66)

```ts
// locale を、言語の設定とするブラウザで、アプリを開く。言語の設定は、必ず指定する。指定しないと、英語になる(ADR-0016)。
async function openApp(browser: Browser, locale: string): Promise<Page> {
  const context = await browser.newContext({ locale });
  const page = await context.newPage();
  await page.goto('/');
  return page;
}
```

ブラウザコンテキストは、Cookie や `localStorage` を共有しない、独立した場所です。シークレットウィンドウに近いものです([Playwright「Isolation」](https://playwright.dev/docs/browser-contexts)。この節の Playwright の文書は、2027-01-02 に確認)。1つのブラウザの中で、アリスとボブが別々にログインできます。

[e2e/tests/messaging.spec.ts の、送信から即時の表示まで](../../../../ca-chat-app/blob/v0.1.0/e2e/tests/messaging.spec.ts#L236-L245)

```ts
  // Alice が、最初のメッセージを送る。送信した端末に示され、入力欄が空になる(MSG-07)。
  await send(alicePage, 'こんにちは');
  const first = [{ sender: alice, body: 'こんにちは' }];
  await expectMessages(alicePage, first);
  await expect(alicePage.getByRole('textbox', { name: '本文' })).toHaveValue('');
  // 成立していない会話を開いていた Bob に、操作をしなくても、示される(MSG-13、MSG-14)。
  await expectMessages(bobPage, first);
  // 双方の一覧に、操作をしなくても、相手が現れる(CNV-10)。
  await expect(listed(bobPage, alice)).toBeVisible();
  await expect(listed(alicePage, bob)).toBeVisible();
```

送るのはアリスだけです。ボブの画面には何も操作していません。それでもメッセージが現れることを見ています。ca-chat-app の中心の機能を、この数行が確かめています。

### 利用者に見えるもので、探す

テストは、画面の要素を役割と名前で探します。

<!-- 引用ではない -->
```ts
page.getByRole('button', { name: '会話を開く' })
page.getByLabel('相手の識別名')
```

`.btn-primary` のようなクラスの名前では探しません。クラスは見た目の都合で変わりますが、「会話を開く」という名前のボタンは、利用者が使っているものです。役割と名前は、画面を読み上げる道具が使う情報でもあります。Playwright の文書も、この探し方を最も勧めています([Locators](https://playwright.dev/docs/locators))。

例外もあります。メッセージの送信者と本文は、`.sender` と `.body` というクラスで探しています。

当てはまる要素が2つ以上あると、操作は失敗します。写しで `getByRole('button').click()` と書くと、こうなりました。

```text
Error: locator.click: Error: strict mode violation: getByRole('button') resolved to 5 elements:
    1) <button … >日本語</button> aka getByRole('button', { name: '日本語' })
    2) <button … >English</button> aka getByRole('button', { name: 'English' })
    3) <button type="submit">ログイン</button> aka getByRole('button', { name: 'ログイン' })
```

たまたま最初に見つかった要素を押して、先へ進むことはありません。テストの中の `exact: true` も、このためです。名前は、指定しなければ部分の一致で探します。「ログイン」は「ログインしている利用者」にも当てはまります。

### 待つ時間を、書かない

このテストには「3秒待つ」という行がありません。

- **操作は、できるようになるまで待ちます。** `click()` は、要素が見えて、動きが止まり、押せる状態になるまで待ってから押します([Auto-waiting](https://playwright.dev/docs/actionability))。
- **表明は、満たすまでくり返します。** `await expect(…).toBeVisible()` は、見えるまで確かめ直します。この設定では5秒まで待ちます([Assertions](https://playwright.dev/docs/test-assertions))。

決まった時間を待つ書き方は、短ければ落ち、長ければ毎回むだに待ちます。

画面の外にあるものには、`toPass` を使います。

[e2e/tests/messaging.spec.ts の readNotice の前半](../../../../ca-chat-app/blob/v0.1.0/e2e/tests/messaging.spec.ts#L32-L45)

```ts
// 連絡先に届いた、その件名の案内を、テストのための受け口から読み、本文を返す(AUTH-09)。
// 再設定と、連絡先の変更の案内は、応答の後に送られるため、届くまで、取得を繰り返して待つ(ADR-0013)。
async function readNotice(request: APIRequestContext, contact: string, subject: string): Promise<string> {
  const api = `${process.env.CHAT_TEST_MAIL_API}/api/v1`;
  let ids: string[] = [];
  await expect(async () => {
    const found = await request.get(`${api}/search`, {
      params: { query: `to:"${contact}" subject:"${subject}"` },
    });
    expect(found.ok()).toBe(true);
    const { messages } = (await found.json()) as { messages: { ID: string; Subject: string }[] };
    expect(messages.map((mail) => mail.Subject)).toEqual([subject]);
    ids = messages.map((mail) => mail.ID);
  }).toPass({ timeout: 10_000 });
```

再設定のメールは、応答を返した後に送られます([理由](../04-security/05-rate-limit-and-information-leak.md#時間からも知られる))。申し込みの直後に読んでも、まだ届いていないかもしれません。`toPass` は、中の表明がすべて通るまで、かたまりごとやり直します。

### 1回ごとに、作り直す

`make e2e` は、始める**前に** PostgreSQL とメールの受け口を消します。写しで、消さずに2回続けて動かすと、2回目は落ちました。

```text
  Array [
    "登録の手続きのご案内",
+   "登録の手続きのご案内",
  ]
```

1回目のメールが残っていて、2通見つかったためです。このテストは、いつも同じメールアドレスと識別名で登録します。`pgstore` や `apptest` のテストは、逆に、毎回違う値を使って、残ったデータの影響を避けています。

## なぜこうしたか

| 採らなかった案 | 理由 |
|---|---|
| 表明や、偽の実装を作るライブラリを使う | 加えないと決めた。標準の仕組みで書く |
| 画面の部品をテストする道具を加える | 表示は、E2E テストと、手での確認で見る。要ると分かった時点で加える |
| テストの間でデータを消す操作を、アプリに設ける | テストのためだけの操作を、アプリが持つことになる |
| ほかの E2E テストの道具 | 比較はしていない。前のプロジェクトで確かめた道具を移した |

出所は、ADR-0006「決定」「検討した代替案」です。

E2E テストで確かめているのは Chromium だけです。イメージには Firefox と WebKit も入っていますが、使っていません。対応するブラウザは、Chrome と Edge だけと決めています([仕様](../../../../ca-chat-app/blob/v0.1.0/docs/spec.md)の CMN-14)。

## つまずきやすい点

- **E2E テストが落ちても、原因の場所は分からない。** 分かるのは「画面に出なかった」ことだけです。名前を1文字間違えたボタンでは、30秒待った後に `waiting for getByRole(…)` と表示されました。先に `make server-test` と `make client-test` を見ます。
- **E2E テストの前に、ビルドが要る。** `make e2e` はビルドから行います。`docker compose run` だけを直接使うと、古いイメージのまま動きます。
- **`await` を忘れると、確かめずに通ることがある。** Playwright の表明は非同期です。`await` がないと、結果を待たずに次へ進みます。
- **`go test` の単独の実行では、データベースのテストが落ちる。** 接続の指定がないためです。速い層だけを動かす方法は、[層ごとのテスト](../02-clean-architecture/12-testing-by-layer.md#動かしてみる)にあります。

## 次に読む資料

[静的な検査](02-static-analysis.md)
