# クライアントの分け方

## この資料で分かること

- `client/src/` の4つの部分と、`import` してよい向き
- サーバーの層を、クライアントに重ねなかった理由
- それでも使われている、依存性逆転
- 画面の切り替えに、URL の経路を使わない理由

先に読む資料: [Svelte、TypeScript、Vite](01-svelte-typescript-vite.md)、[Clean Architecture の考え方](../02-clean-architecture/01-concepts.md)

## 4つの部分

```mermaid
flowchart TB
  M["起動<br>main.ts"]
  U["表示<br>ui/"]
  S["状態と手順<br>state/"]
  A["通信<br>api/"]
  M --> U
  M --> S
  M --> A
  U --> S
  A -.->|"型だけ"| S
```

矢印は `import` の向きです。

| 部分 | 置くもの | 知らないもの |
|---|---|---|
| `ui/` | 画面の部品、文言、見た目 | サーバーとの通信の仕方 |
| `state/` | 何を示しているか、操作されたら何をするか | Svelte、`fetch`、`WebSocket`、画面の文 |
| `api/` | 要求を送り、応答を読む。配信を受ける | 画面、Svelte |
| `main.ts` | 3つをつなぐ。アドレスや保存領域など、ブラウザから得るものを渡す | — |

中心は `state/` です。**誰にも依存しません**。

## 層を重ねなかった理由

サーバーには7つの層があります。クライアントも同じ形にする案は、検討のうえで退けられました。

> ビジネスルールは、サーバーが担い、端末には、守る対象がない
> — [ADR-0002](../../../../ca-chat-app/blob/v0.1.0/docs/adr/0002-client-implementation.md)「検討した代替案」

「クライアントには層構造を重ねない」は、開発者の要求でもあります(同「背景」)。

本文は2,000文字まで、という規則を例にします。クライアントでも確かめれば、送る前に教えられて親切です。しかし守りにはなりません。利用者は、ブラウザを通さずに要求を送れるからです。サーバーが必ず確かめるので、クライアントの確認は写しになります。

ca-chat-app のクライアントは、その写しも持ちません。

[client/src/state/conversation.ts の send の一部](../../../../ca-chat-app/blob/v0.1.0/client/src/state/conversation.ts#L162-L166)

```ts
    const { generation, conversationId } = conversation;
    // 本文は、送る前に検証しない。正は、サーバーである。
    const body = conversation.draft;
    // 本文を変えずに送り直すときは、同じ送信の識別子を添える(MSG-08)。
    const sendId = retry !== null && retry.body === body ? retry.sendId : newSendId();
```

空の本文でも長すぎる本文でも、そのまま送り、断られたら理由を示します。送る前に教えられない代わりに、上限を変える時に直す判定は1か所で済みます(解釈)。画面の「50文字まで」のような説明文は写しなので、合わせて直します。

Clean Architecture は、守りたい規則を、変わりやすいものから離すための構造です([考え方](../02-clean-architecture/01-concepts.md#依存規則))。守る規則がない所に層だけを作っても、得るものがありません。

### それでも、似ている所

| サーバー | クライアント | 似ている点 |
|---|---|---|
| 出力ポート(`outport`) | `state/types.ts` の `Transport` | 使う側がインターフェイスを決める |
| 出力側のアダプター(`pgstore` など) | `api/transport.ts` | 決められた形を実装する |
| 組み立て(`app`) | `main.ts` | 実物を作って渡す |
| ユースケース | `state/` の手順 | 外の仕組みを知らない |
| ドメイン | なし | — |

同じ考え方(依存性逆転)を、要る所にだけ使っています。「Clean Architecture か、そうでないか」の二択ではありません。

## 使う側が、インターフェイスを決める

[client/src/state/types.ts の Transport の一部](../../../../ca-chat-app/blob/v0.1.0/client/src/state/types.ts#L96-L131)

```ts
// Transport は、状態と手順が、通信に求める操作。応答を待つ時間(CMN-08)は、状態と手順が計る。
// 示すもののない成功は、null である。
export interface Transport {
  // ログイン状態を確かめる(AUTH-23)。
  currentUser(): Promise<Result<Profile>>;
  login(contact: string, secret: string): Promise<Result<Profile>>;
  // …(略)
  // 配信の接続を開く(MSG-13)。
  // onSessionEnded は、ログイン状態が無効になったために、サーバーが接続を閉じた時に、呼ぶ(AUTH-26)。ほかの閉じ方では、呼ばない。
  openStream(onDelivery: (delivery: Delivery) => void, onSessionEnded: () => void): Stream;
  // …(略)
  sendMessage(target: SendTarget, sendId: string, body: string): Promise<Result<Message>>;
  // 履歴を求める(MSG-15)。before は、起点のメッセージの順序であり、null は、指定がないことを表す。
  readHistory(conversationId: string, before: number | null): Promise<Result<History>>;
}
```

`state/` の言葉で書いてあります。URL も、HTTP のメソッドも、状態コードも出てきません。

実装は `api/` にあります。

[client/src/api/transport.ts の createTransport の始まり](../../../../ca-chat-app/blob/v0.1.0/client/src/api/transport.ts#L164-L173)

```ts
// createTransport は、origin(アプリを開いた出所)のサーバーと通信する、Transport を作る。
export function createTransport(origin: string): Transport {
  const session = new URL('/api/session', origin);

  return {
    currentUser: () => request('GET', session, parseProfile),
    login: (contact: string, secret: string) => request('POST', session, parseProfile, { contact, secret }),
    logout: () => request('DELETE', session, parseEmpty),
    apply: (contact: string, language: Language) =>
      request('POST', new URL('/api/registrations', origin), parseEmpty, { contact, language }),
```

戻り値の型 `Transport` が、約束を守っているかの検査になります。操作を1つ書き忘れれば、型の検査が失敗します。

TypeScript の型は、名前ではなく中身の形で合うかどうかが決まります([TypeScript Handbook「Type Compatibility」](https://www.typescriptlang.org/docs/handbook/type-compatibility.html)。2027-01-02 に確認)。`implements` と書かなくても、必要なメソッドが揃っていれば通ります。Go の[暗黙の実装](../02-clean-architecture/01-concepts.md#go-では実装すると書かない)と同じです。

つなぐのは `main.ts` です。

[client/src/main.ts の createApp の呼び出し](../../../../ca-chat-app/blob/v0.1.0/client/src/main.ts#L46-L51)

```ts
const app = createApp({
  transport: createTransport(window.location.origin),
  // 送信の識別子は、乱数から作る(MSG-08)。サーバーが受け付ける形(小文字の、UUID の文字列の形)である。
  newSendId: () => crypto.randomUUID(),
  language: () => language.get(),
});
```

`newSendId` と `language` も、外から渡しています。乱数を中で作ると、テストで値を決められないためです。[サーバーのユースケースが、時計と乱数を受け取る](../02-clean-architecture/05-usecase.md#時計と乱数は外から受け取る)のと同じ理由です。

## 届いたものは、確かめてから使う

`api/` の仕事は、送ることだけではありません。

[client/src/api/transport.ts の parseMessage](../../../../ca-chat-app/blob/v0.1.0/client/src/api/transport.ts#L50-L57)

```ts
function parseMessage(value: unknown): Message | undefined {
  if (!isRecord(value)) return undefined;
  const { conversationId, position, senderId, sentAt, body } = value;
  if (typeof conversationId !== 'string' || typeof senderId !== 'string' || typeof body !== 'string') return undefined;
  if (typeof position !== 'number' || !Number.isSafeInteger(position)) return undefined;
  if (!isDateTime(sentAt)) return undefined;
  return { conversationId, position, senderId, sentAt, body };
}
```

引数の型は `unknown` です。「何か分からない」という型で、確かめるまで中を読めません。サーバーの応答が約束と違えば、`undefined` を返し、操作の失敗として扱います。

確かめずに通すと、食い違いは遠くで現れます。たとえば `position` が文字列になっていたら、並べ替えの結果がおかしくなります。原因が通信にあるとは、なかなか気付けません。入口で止めれば、場所が分かります(解釈)。

知らない項目は読み飛ばします。サーバーが応答に項目を足しても、クライアントは壊れません。サーバーが要求を読む時も、同じ扱いです([JSON を、厳しく読む](../03-server/02-http-api.md#json-を厳しく読む))。

## 向きを、検査で守る

規則は ESLint の設定に書いてあります。

[client/eslint.config.js の、状態と手順の規則](../../../../ca-chat-app/blob/v0.1.0/client/eslint.config.js#L89-L107)

```js
        'error',
        {
          patterns: [
            { regex: intoUI, message: '状態と手順(state/)は、表示(ui/)を、import しない。' },
            { regex: intoAPI, message: '状態と手順(state/)は、通信(api/)を、import しない。' },
            { regex: intoSvelte, message: '状態と手順(state/)は、Svelte を、import しない。' },
          ],
        },
      ],
    },
  },
  {
    // 通信は、表示と、Svelte を、import しない。状態と手順は、型だけを、import してよい。
    files: ['src/api/**'],
    rules: {
      '@typescript-eslint/no-restricted-imports': [
        'error',
        {
          patterns: [
```

写しにわざと違反を書いて、止まることを確かめました(2027-01-02)。

| 書いた違反 | 結果 |
|---|---|
| `ui/` から `createTransport` を `import` する | 表示(ui/)は、通信(api/)を、import しない |
| `state/store.ts` から `svelte` を `import` する | 状態と手順(state/)は、Svelte を、import しない |
| `api/` から `state/` の定数を `import` する | import してよいのは、型だけである |
| `import { type Profile }` と書く | `import type` に直すように求める |
| `import('./texts-en')` と書く | import() は、使わない |

3行目と4行目は、TypeScript に特有の話です。`import type { … }` は、ビルドで行ごと消えます。一方、`import { type Profile }` は、型だけが消えて、ファイルの読み込みが残ることがあります。**型だけの依存なら、実行時には何もつながっていない**。この違いを守るための規則です。

5行目の `import()` は、実行時に行き先を決められます。行き先が文字列の組み立てになると、向きの検査が読めません。

サーバーの側の検査は、[構造を検査で守る](../02-clean-architecture/11-enforcing-structure.md)にあります。クライアントでは、部分の**中**の分け方は検査しません。ファイルが膨らんだら、レビューで気付いて分けることになっています(ADR-0002「帰結」)。

## `state/` の中

| ファイル | 受け持つこと |
|---|---|
| `app.ts` | どの画面を示すか。ログイン、登録、再設定、ログアウト |
| `chat.ts` | 会話のまとめ役。相手を探す。届いたものを振り分ける |
| `list.ts` | 会話の一覧 |
| `conversation.ts` | 開いている会話。履歴と送信 |
| `account.ts` | ログイン済みの画面の、3つの編集 |
| `language.ts` | 表示言語 |
| `link.ts` | メールのリンクの断片から、種類と資格を読み取る |
| `store.ts`、`request.ts`、`messages.ts` | 共通の仕組み |
| `types.ts`、`screens.ts` | 型 |

`list.ts` と `conversation.ts` は、お互いを知りません。それでも、メッセージを送れば一覧の並びも変わります。つなぐのは `chat.ts` です。

[client/src/state/chat.ts の createChat の一部](../../../../ca-chat-app/blob/v0.1.0/client/src/state/chat.ts#L75-L86)

```ts
  const list = createList({ transport, ask: requests.ask, learn, onChange: publish });
  const conversation = createConversation({
    transport,
    ask: requests.ask,
    newSendId,
    profileOf,
    onSent: (partnerId, message) => {
      list.reflect(message);
      noteEstablished(partnerId, message);
    },
    onChange: publish,
  });
```

`conversation` は「送信が完了した」と `onSent` で知らせるだけです。それを一覧に反映すると決めているのは `chat.ts` です。2つが直接呼び合うと、片方だけを読んでも動きが分からなくなります(解釈)。

このコードの `create…` は、クラスを使わずに物を作る書き方です。中の変数は外から触れず、返した関数だけが窓口になります。

`chat` と `account` は、**1回のログインに1つずつ**作ります。ログアウトすると丸ごと捨てます。前の人の会話を消し忘れる心配がありません。

## 画面は、状態から選ぶ

多くの Web アプリでは、URL の経路と画面が対応します。ca-chat-app のアドレスは、どの画面でも `http://localhost:8080/` のままです。示す画面は、`state/app.ts` が持つ [Screen](01-svelte-typescript-vite.md#印で見分ける型) だけで決まります。

| | 経路で選ぶ | 状態で選ぶ(ca-chat-app) |
|---|---|---|
| 画面のアドレスを人に渡す | できる | できない |
| ブラウザの「戻る」 | 前の画面に戻る | アプリを開く前のページに戻る |
| あり得ない画面が開かれる | 経路ごとに確かめる | 起こらない |
| 要るもの | 経路の仕組みと、サーバーの設定 | なし |

アドレスで開く必要があるのは、メールのリンクの3つだけです。それは[断片](../04-security/04-tokens-and-links.md#資格を断片に置く)で見分けられます。会話ごとのアドレスのような要求が出てきた時に、改めて検討することになっています([ADR-0012](../../../../ca-chat-app/blob/v0.1.0/docs/adr/0012-confirmation-link-and-screen-switching.md)「検討した代替案」)。

画面を離れる時には、必ず通る関数があります。

[client/src/state/app.ts の leave](../../../../ca-chat-app/blob/v0.1.0/client/src/state/app.ts#L84-L96)

```ts
  // leave は、今の画面を離れる。配信の接続を閉じ、前の画面の情報を捨てて、新しい世代を返す。
  function leave(): number {
    generation += 1;
    stream?.close();
    stream = null;
    credential = null;
    sessionEnded = false;
    if (screen.kind === 'home') {
      screen.chat.close();
      screen.account.close();
    }
    return generation;
  }
```

接続を閉じ、メールのリンクの資格を捨て、会話を捨てます。画面ごとに片付けを書くと、どこかで漏れます。1か所に集めたので、画面を増やしても片付けが付いてきます。`generation` の役割は、[次の資料](03-state-and-realtime.md#遅れて届いた結果を捨てる)で説明します。

## ブラウザの出来事を受ける

`main.ts` は、つなぐほかに、ブラウザが知らせる出来事を3つ受けます。

| 出来事 | 起こる時 | 行うこと |
|---|---|---|
| `hashchange` | 開いている画面で、メールのリンクを開いた | 資格を読み、リンクの画面に替える |
| `pageshow` | 画面が示された。復元を含む | 復元なら、読み込み直す |
| `storage` | 同じブラウザの別の画面が、表示言語を変えた | [表示言語を替える](04-i18n.md#ほかの画面にも伝える) |

`hashchange` が要るのは、`#` より後ろだけが変わっても、ブラウザがページを読み込み直さないためです。起動の時だけ断片を読む作りだと、リンクを開いても何も起こりません。

`pageshow` は、気付きにくい問題への備えです。

[client/src/main.ts の、復元された画面の読み込み直し](../../../../ca-chat-app/blob/v0.1.0/client/src/main.ts#L79-L85)

```ts
// 別のページから戻った時に、ブラウザが、離れた画面を、そのまま復元した場合は、読み込み直す(CMN-15)。
// 復元は、応答の指定に依らず、古い画面のままになるためである(ADR-0003)。入力されていた値は、残らない。
window.addEventListener('pageshow', (event) => {
  if (event.persisted) window.location.reload();
});

mount(App, { target, props: { app, language } });
```

ブラウザは、離れたページを丸ごとメモリに残しておき、「戻る」ですぐに復元することがあります。バックフォワードキャッシュ(bfcache)と呼ばれます。HTTP の応答を保つキャッシュとは別物で、残るのは動いていたプログラムの状態まで含みます([web.dev「Back/forward cache」](https://web.dev/articles/bfcache)。2027-01-02 に確認)。そのため `Cache-Control` を正しく付けても、古い画面が戻ってきます。

`persisted` が真なら復元です。読み込み直せば、いつもサーバーが今配っている画面になります。代わりに、入力していた文字は消えます。開発者が承知で選んだ動きです([ADR-0003](../../../../ca-chat-app/blob/v0.1.0/docs/adr/0003-client-server-communication.md)「帰結」)。

## テストは、どこを確かめるか

クライアントのテストは、`state/` と、日時の表記が対象です。通信は偽の実装に替えます。

[client/src/state/chat.test.ts の、履歴の応答を待つ間の配信](../../../../ca-chat-app/blob/v0.1.0/client/src/state/chat.test.ts#L376-L384)

```ts
  it('履歴の応答を待つ間に届いたメッセージを、欠かさない', async () => {
    await find(bob, CONV);

    // 履歴の応答は、このメッセージが保管される前の姿である。
    deliver(message(3));
    last(transport.histories).response.reply(ok({ messages: [message(1), message(2)], hasMore: false }));
    await settle();
    expect(positions()).toEqual([1, 2, 3]);
  });
```

履歴の応答を**返す前に**、メッセージを届けています。本物のサーバーでは、狙って起こすのが難しい順番です。`FakeTransport` は、要求を覚えておき、テストが `reply` を呼んだ時に結果を返します。

`state/` がブラウザも Svelte も知らないので、ブラウザを起動せずに動きます。311件が約0.5秒で終わりました(2027-01-02)。

確かめていない所も、はっきりしています。

| 部分 | 確かめる手段 |
|---|---|
| `state/`、`ui/` の日時の表記 | Vitest の自動テスト |
| `ui/` の残り | 型の検査、E2E テストの1つの流れ、開発者の手での確認 |
| `api/`、`main.ts` | 同上 |

画面の部品をテストする道具は、入れていません([ADR-0006](../../../../ca-chat-app/blob/v0.1.0/docs/adr/0006-check-and-test-tools.md)「決定」)。だからこそ、難しい手順を `ui/` に書かず `state/` に寄せることに意味があります(解釈)。

## なぜこうしたか

| 採らなかった案 | 理由 | 出所 |
|---|---|---|
| クライアントにも、サーバーと同じ層を置く | 守るビジネスルールがない | ADR-0002「検討した代替案」 |
| 部品から、直接 `fetch` を呼ぶ | 手順のテストに、画面の組み立てが要る | 同上 |
| `state/` が `api/` を `import` する | テストで、ブラウザの通信の機能を差し替えることになる | 同上 |
| 向きを決めるだけで、検査しない | 守れているかが、レビューに頼ることになる | 同上 |
| 状態の管理や、経路の切り替えのライブラリを使う | 実行時の依存物を Svelte だけにする | 同「決定」 |

## つまずきやすい点

- **`state/` の関数は、画面の言葉を返さない。** `noticeFor` が返すのは `'tryLater'` のような種類です。文にするのは `ui/` です([多言語対応](04-i18n.md#状態は種類だけを持つ))。
- **`state/types.ts` は `api/` の型ではない。** 通信の形が変わっても、まず直すのは `api/transport.ts` です。
- **`App` が2つある。** `state/app.ts` の `App` は型、`ui/App.svelte` は部品です。
- **「戻る」でログインの画面に戻らない。** 仕様どおりの動きです(AUTH-23)。画面の中の「ログインの画面へ」を使います。
- **クライアントに確認がないのは、手抜きではない。** サーバーが必ず確かめます。反対に、クライアントに確認を足しても、サーバーの確認は省けません。

## 次に読む資料

[状態と、即時の反映](03-state-and-realtime.md)
