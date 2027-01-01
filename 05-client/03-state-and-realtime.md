# 状態と、即時の反映

## この資料で分かること

- 状態が変わったことを、画面がどう知るか
- 要求の結果を4つに分け、待つ時間を1か所で計る方法
- 遅れて届いた応答で、画面が壊れないようにする方法
- 履歴、配信、自分の送信という3つの道から届くメッセージを、抜けも重なりもなく並べる方法

先に読む資料: [クライアントの分け方](02-client-structure.md)、[WebSocket による配信](../03-server/03-websocket.md)

## 状態が変わったことを伝える

`state/` は Svelte を知りません。それでも、状態が変われば画面も変わります。間にあるのは、小さな仕組み2つです。

```mermaid
flowchart LR
  OP["利用者の操作"] --> F["手順<br>state/"]
  NET["応答、配信"] --> F
  F -->|"set"| ST["Store"]
  ST -->|"listener を呼ぶ"| W["watch<br>ui/"]
  W -->|"Svelte が書き換える"| V["画面"]
```

### 状態の側: Store

[client/src/state/store.ts の createStore](../../../../ca-chat-app/blob/v0.1.0/client/src/state/store.ts#L16-L36)

```ts
export function createStore<T>(initial: T): Store<T> {
  let value = initial;
  const listeners = new Set<Listener<T>>();
  return {
    get: () => value,
    set(next) {
      value = next;
      for (const listener of listeners) listener(value);
    },
    subscribe(listener) {
      listeners.add(listener);
      return () => {
        listeners.delete(listener);
      };
    },
    close(last) {
      listeners.clear();
      value = last;
    },
  };
}
```

値を1つ持ち、替わるたびに、登録された関数を呼びます。よくある名前で言えば、オブザーバー(observer)の形です。

`close` は、登録を消してから値を入れ替えます。ログアウトの時に使います。画面に知らせずに中身を空にするので、消えていく画面が最後に空の会話を示すことがありません(解釈)。

### 画面へ伝える: watch

[client/src/ui/watch.svelte.ts の watch](../../../../ca-chat-app/blob/v0.1.0/client/src/ui/watch.svelte.ts#L7-L23)

```ts
export function watch<T>(
  read: () => T,
  subscribe: (listener: (value: T) => void) => () => void,
): { readonly current: T } {
  let value = $state.raw(untrack(read));
  $effect(() => {
    value = read();
    return subscribe((next) => {
      value = next;
    });
  });
  return {
    get current() {
      return value;
    },
  };
}
```

Svelte の外の知らせを、Svelte の値に写します。

- `subscribe` が、やめるための関数を返します。それをそのまま `$effect` の戻り値にしています。Svelte は、部品が消える時と、`$effect` をやり直す時に、この関数を呼びます([Svelte「$effect」](https://svelte.dev/docs/svelte/$effect)。2027-01-02 に確認)。登録の消し忘れが起こりません。
- `read` が部品の引数を読んでいれば、それが替わった時に登録し直します。

Svelte の文書は、`$effect` の中で状態を書き換えることを、ふつうは勧めていません(同)。計算で済むなら `$derived` で足りるからです。ここは、Svelte の外にある状態とつなぐ場所なので、例外に当たります(解釈)。

`state/` が Svelte を `import` するなら、`watch` は要りませんでした。代わりに、手順のテストに Svelte の仕組みが付いてきます。

### 値は、書き換えずに作り直す

画面に示す状態は、`{ ...conversation, ...patch }` の形で改めます。元の値には手を付けず、新しい値を作ります。

`watch` が使う `$state.raw` は、**別の値に入れ替えた時だけ**反応します。中の項目を書き換えても気付きません([Svelte「$state」](https://svelte.dev/docs/svelte/$state)「$state.raw」。2027-01-02 に確認)。型に `readonly` が付いているのは、うっかり `messages.push(…)` と書くのを型の検査で止めるためです(解釈)。

## 要求の結果を、4つに分ける

[client/src/state/types.ts の Result](../../../../ca-chat-app/blob/v0.1.0/client/src/state/types.ts#L41-L47)

```ts
// Result は、要求の結果。成功、拒否(符号)、失敗、到達できない、のいずれかである。
export type Result<T> =
  | { kind: 'ok'; value: T }
  // fields は、符号が profile_invalid の場合にだけ、入る。
  | { kind: 'rejected'; code: string; fields?: ProfileErrors }
  | { kind: 'failed' }
  | { kind: 'unreachable' };
```

| 種類 | 意味 | 例 |
|---|---|---|
| `ok` | 成功 | 200 と、読めた本体 |
| `rejected` | サーバーが決まりに従って断った | 本文が空、ログインしていない |
| `failed` | 処理できなかった。応答を読めなかった | 500、約束と違う JSON |
| `unreachable` | 応答そのものがない | 通信が切れている |

サーバーの[拒否と失敗の区別](../02-clean-architecture/04-ports.md#拒否と失敗を分ける)が、ここまで続いています。拒否には理由を示し、ほかの2つには「完了できなかった」とだけ示します。

[client/src/api/transport.ts の request](../../../../ca-chat-app/blob/v0.1.0/client/src/api/transport.ts#L142-L162)

```ts
  let response: Response;
  try {
    response = await fetch(url, init);
  } catch {
    return { kind: 'unreachable' };
  }
  let value: unknown;
  try {
    value = await response.json();
  } catch {
    return { kind: 'failed' };
  }
  if (response.ok) {
    const parsed = parse(value);
    return parsed === undefined ? { kind: 'failed' } : { kind: 'ok', value: parsed };
  }
  const { error: code, fields } = isRecord(value) ? value : {};
  if (typeof code !== 'string' || code === 'internal') return { kind: 'failed' };
  if (code === 'profile_invalid') return { kind: 'rejected', code, fields: parseProfileErrors(fields) };
  return { kind: 'rejected', code };
}
```

`fetch` の `Promise` が失敗になるのは、通信そのものができなかった時です。**404 でも 500 でも、`fetch` としては成功**です([Fetch Standard](https://fetch.spec.whatwg.org/#fetch-method)。2027-01-02 に確認)。成功の応答かどうかは、`response.ok` で確かめます。

例外を外へ投げず、値で返しています。`Promise<Result<…>>` という型を見れば、失敗する場合があると分かります。`kind` を確かめないと `value` を読めないので、失敗の扱いを忘れにくくなります。

### 10秒だけ待つ

[client/src/state/request.ts の withTimeout](../../../../ca-chat-app/blob/v0.1.0/client/src/state/request.ts#L9-L26)

```ts
// withTimeout は、要求の結果を、応答を待つ時間のうちに限って、返す。
// 時間の後に届いた結果は、成功であっても、捨てる(CMN-08)。
export function withTimeout<T>(request: Promise<Result<T>>): Promise<Outcome<T>> {
  return new Promise((resolve) => {
    const timer = setTimeout(() => resolve({ kind: 'timeout' }), RESPONSE_TIMEOUT_MS);
    request.then(
      (result) => {
        clearTimeout(timer);
        resolve(result);
      },
      () => {
        // 通信は、結果を、値で返す約束である。例外は、失敗として扱う。
        clearTimeout(timer);
        resolve({ kind: 'failed' });
      },
    );
  });
}
```

`Promise` の結果は、1度決まると変わりません。先に時間切れで `resolve` していれば、後から届いた応答の `resolve` は何もしません。「遅れて届いた結果は捨てる」(CMN-08)が、この性質だけで実現しています。

注意が1つあります。**時間切れは、要求の取り消しではありません。** サーバーは処理を続け、メッセージを保管しているかもしれません。画面には「完了できませんでした」と出ているのに、です。この食い違いを扱うのが、後で出てくる[送信の識別子](#送り直しても2通にしない)です。

時間を計るのは `state/` で、`api/` は計りません。[偽の通信](02-client-structure.md#テストはどこを確かめるか)に替えたテストで、時計を進めて確かめられます。

## 遅れて届いた結果を、捨てる

要求を送ってから応答が届くまでの間に、利用者は別のことをします。

1. ボブとの会話を開く。履歴を求める。
2. 応答が来る前に、キャロルとの会話を開く。
3. ボブとの履歴が届く。

何もしなければ、キャロルとの会話に、ボブとのメッセージが並びます。遅い通信でしか起こらず、手元ではなかなか見つかりません。

防ぎ方は、**送った時の番号を覚えておき、届いた時に今の番号と比べる**ことです。

[client/src/state/conversation.ts の readLatest](../../../../ca-chat-app/blob/v0.1.0/client/src/state/conversation.ts#L113-L131)

```ts
  // readLatest は、最新のメッセージからの履歴を求める(MSG-15)。
  function readLatest(id: string, origin: Origin): void {
    const generation = held.get()?.generation ?? 0;
    ask(transport.readHistory(id, null), (outcome) => {
      if (!isCurrent(generation)) return;
      if (outcome.kind !== 'ok') {
        if (origin === 'open') update({ status: 'failed', notice: noticeFor('history', outcome) });
        // 利用者の操作でない要求は、符号に依らず、取得できなかったことを示す。
        else update({ historyLost: true });
        return;
      }
      // 応答を待つ間に届いたメッセージと、合わせる。
      update({
        status: 'open',
        messages: merge(outcome.value.messages),
        hasMore: outcome.value.hasMore,
      });
    });
  }
```

`generation` は、会話を開くたびに1つ進みます。同じ会話を開き直した時も進むので、会話の識別子を比べるより確実です。

同じ守りが、3つの範囲にあります。

| 範囲 | 仕組み | 替わるきっかけ |
|---|---|---|
| 画面 | `app.ts` の `generation` | 画面を離れる |
| 1回のログイン | `request.ts` の `closed` | ログイン済みの画面を離れる |
| 1つの会話 | `conversation.ts` の `generation` | 会話を開く |

写しで、画面と会話の確認を1つずつ消すと、それぞれ対応するテストが1つ落ちました(2027-01-02)。

| 消した確認 | 落ちたテスト |
|---|---|
| `app.ts` の、アプリを開く手順の `generation` | 確かめている間に、行き先を開くと、確かめた結果を捨てる |
| `readLatest` の `isCurrent` | 会話を開き直すと、前の会話についての、要求の結果を捨てる |

## 開く順を守る

アプリを開いてから画面が出るまでの流れです。

```mermaid
sequenceDiagram
  participant U as ui
  participant A as state/app
  participant T as api
  participant S as サーバー
  U->>A: 開く
  A->>T: currentUser
  T->>S: GET /api/session
  S-->>A: 利用者
  A->>T: openStream
  T->>S: GET /api/stream
  S-->>A: 接続が成り立った
  A->>T: listConversations
  Note over A: 画面を home に替える
  T->>S: GET /api/conversation-list
  S-->>A: 会話の一覧
```

[client/src/state/app.ts の connect の一部](../../../../ca-chat-app/blob/v0.1.0/client/src/state/app.ts#L160-L173)

```ts
    stream = opening;
    void withTimeout(opening.opened).then((outcome) => {
      if (gen !== generation) return;
      if (outcome.kind !== 'ok') {
        // 成り立たなかった接続は、閉じる。表示の後に成り立った接続を、残さないためである。
        leave();
        show({ kind: 'incomplete' });
        return;
      }
      // 会話の一覧は、接続が成り立った後に求める。先に求めると、その間に保管されたメッセージが、並びから欠ける(CNV-10、
      // ADR-0003)。
      chat.loadList();
      const contactChanged = contactChangedOf === me.id;
      contactChangedOf = null;
```

接続が**成り立ってから**、一覧を求めます。同時に始めるほうが速く見えます。しかし、次の順で抜けが出ます。

1. 一覧が返る。
2. 新しいメッセージが保管される。一覧には入っていない。
3. 接続が成り立つ。メッセージはもう配り終わっていて、届かない。

接続を先にすれば、一覧を求めた後のメッセージは必ず接続から届きます。代わりに、同じメッセージが一覧と接続の両方に現れることがあります。**抜けは取り戻せませんが、重なりは消せます。** だから重なる側に倒します。

この順を入れ替えると、テストが2つ落ちました(2027-01-02)。

## 3つの道を、1つに合わせる

メッセージは3つの道から届きます。

| 道 | 届く時 |
|---|---|
| 履歴の応答 | 会話を開いた。過去へ遡った |
| 配信 | 誰かが送った。自分が送ったものも届く |
| 送信の応答 | 自分が送り終えた |

自分の送信は、応答と配信の両方で届きます。どちらが先かは決まっていません([ADR-0003](../../../../ca-chat-app/blob/v0.1.0/docs/adr/0003-client-server-communication.md)「帰結」)。

順番ごとに場合分けを書く代わりに、どの道から来ても同じ関数に通します。

[client/src/state/messages.ts の mergeMessages](../../../../ca-chat-app/blob/v0.1.0/client/src/state/messages.ts#L7-L17)

```ts
export function mergeMessages(current: readonly Message[], incoming: readonly Message[]): readonly Message[] {
  const positions = new Set(current.map((message) => message.position));
  const added: Message[] = [];
  for (const message of incoming) {
    if (positions.has(message.position)) continue;
    positions.add(message.position);
    added.push(message);
  }
  if (added.length === 0) return current;
  return [...current, ...added].sort((a, b) => a.position - b.position);
}
```

見分ける値は `position` です。サーバーが会話ごとに付けた通し番号なので、同じ番号なら同じメッセージです。届いた順も、このプログラムの時計も使いません。

この関数には、うれしい性質があります。**何回通しても、どの順で通しても、結果が同じです。** だから「先に届いたのはどちらか」を考えなくて済みます。

履歴の応答も、置き換えずに合わせます。写しで `merge(…)` を外して応答で置き換えると、「履歴の応答を待つ間に届いたメッセージを、欠かさない」というテストが落ちました(2027-01-02)。

### まだ成立していない会話

初めての相手を開いた時、会話はまだありません。最初の1通で作られます。その間は、会話の識別子が分かりません。

ここで相手が先に送ってきたら、どう見分けるのでしょうか。

[client/src/state/conversation.ts の receive](../../../../ca-chat-app/blob/v0.1.0/client/src/state/conversation.ts#L144-L150)

```ts
  function receive(partnerId: string | null, message: Message): void {
    const conversation = held.get();
    if (conversation === null || conversation.status === 'failed') return;
    // 開いている会話の識別子が、分からなければ、相手から見分けて、識別子を採る。
    if (conversation.conversationId === null && conversation.partnerId === partnerId) adopt(message.conversationId);
    add(message);
  }
```

配信の内容には、会話の参加者2人の識別子が入っています。自分でないほうが、今開いている相手なら、その会話です。そこで分かった識別子を採り、履歴も求めます。届いた1通より前のメッセージが、あるかもしれないためです(解釈)。

識別名ではなく、変わらない識別子で比べます。相手が識別名を変えていても、取り違えません。

## 送り直しても、2通にしない

応答が届かなかった時、送信が済んだかどうかは分かりません。利用者はもう1度「送信」を押します。

[client/src/state/conversation.ts の send の一部](../../../../ca-chat-app/blob/v0.1.0/client/src/state/conversation.ts#L163-L188)

```ts
    // 本文は、送る前に検証しない。正は、サーバーである。
    const body = conversation.draft;
    // 本文を変えずに送り直すときは、同じ送信の識別子を添える(MSG-08)。
    const sendId = retry !== null && retry.body === body ? retry.sendId : newSendId();
    // 相手を指定する形では、最後に得た識別名と、識別する値の、両方を添える。相手が、識別名を変えた後に、その識別名を使う、
    // 別の利用者へ、届かないようにするためである(MSG-06)。
    const partner = profileOf(conversation.partnerId);
    const target = conversationId !== null ? { conversationId } : { partner: partner.handle, partnerId: partner.id };
    update({ sending: true, sendNotice: null });
    ask(transport.sendMessage(target, sendId, body), (outcome) => {
      if (outcome.kind === 'ok') onSent(partner.id, outcome.value);
      if (!isCurrent(generation)) return;
      if (outcome.kind !== 'ok') {
        // 入力された本文を、保つ。
        retry = { body, sendId };
        update({ sending: false, sendNotice: noticeFor('send', outcome) });
        return;
      }
      retry = null;
      const message = outcome.value;
      // 相手を指定した送信の完了で、会話の識別子が分かる。
      if (held.get()?.conversationId === null) adopt(message.conversationId);
      update({ sending: false, draft: '' });
      add(message);
    });
  }
```

送信ごとに、乱数から識別子を作ります。断られるか失敗すると、本文と識別子の組を `retry` に控えます。

| もう1度押した時 | 識別子 | サーバーの動き |
|---|---|---|
| 本文が同じ | 同じもの | 保管済みなら、そのメッセージを返す。なければ保管する |
| 本文を直した | 新しいもの | 別の送信として保管する |

サーバーの側は、[送り直しを見分ける](../03-server/05-transactions-and-locking.md#送り直しを見分ける)で説明しました。**2通にならないのは、両方が約束を守った時だけ**です。

本文を直した時に新しい識別子にするのは、直した内容が捨てられるのを防ぐためです。サーバーは識別子だけを見て、最初の本文を返します。その代わり、先の送信が届いていれば、両方のメッセージが残ります。

`open` の初めにある `retry = null` も大切です。控えを持ったまま別の会話を開き、同じ「了解」を送ると、同じ識別子になります。サーバーは前の会話のメッセージを返し、新しい会話には何も保管されません。

自動では送り直しません。[仕様](../../../../ca-chat-app/blob/v0.1.0/docs/spec.md)が「システムと端末は、自動では、やり直さない」と定めています。利用者が見ていない間に、メッセージが送り直されることはありません。

### 送信の後も、確かめるのは2段

`onSent` は、会話が替わっていても呼びます。一覧の並びは、どの会話への送信でも変わるためです。入力欄を空にするのは、同じ会話が開いたままの時だけです。`if (!isCurrent(generation)) return;` の位置が、その境目になっています。

## 一覧に反映する

届いたメッセージは、一覧の並びも変えます。

- **一覧にある会話**: 最後の送信の日時を新しくして、並べ直す。
- **一覧にない会話**: 1件分だけをサーバーに求めて、加える。

2つ目で、配信の内容だけから作らないのは、足りないものがあるためです。配信には、相手の表示名が入っていません。

ここでも、応答を待つ間に次のメッセージが届くことがあります。そこで、見た中で最も新しい日時を覚えておき、応答の日時と比べて新しいほうを採ります([list.ts の reflect](../../../../ca-chat-app/blob/v0.1.0/client/src/state/list.ts#L176-L187))。「古い応答で、新しい状態を巻き戻さない」という考え方は、メッセージと同じです。

### 相手の名前は、1か所に持つ

相手の表示名は、一覧、会話の見出し、メッセージの送信者の3か所に出ます。それぞれが写しを持つと、片方だけが古い名前になります。

[client/src/state/chat.ts の learn と profileOf](../../../../ca-chat-app/blob/v0.1.0/client/src/state/chat.ts#L94-L104)

```ts
  // learn は、得たプロフィールを覚える。届いた順に、置き換える。画面には、続く publish で現れる。
  function learn(profile: Profile): void {
    profiles.set(profile.id, profile);
  }

  // profileOf は、最後に得たプロフィールを返す。状態が指す相手は、必ず、先に learn で覚えている。
  function profileOf(id: string): Profile {
    const profile = profiles.get(id);
    if (profile === undefined) throw new Error('プロフィールを得ていない相手を、指している');
    return profile;
  }
```

`list.ts` と `conversation.ts` は、相手の識別子だけを持ちます。画面に出す時に、ここから引きます。どこから届いた応答でも `learn` が1つを置き換えるので、3か所が必ずそろいます。

## ログインが終わった時

ログインの終わりには、2つの道で気付きます。

| 道 | きっかけ |
|---|---|
| 配信の接続が、符号 4001 で閉じた | ほかの端末でのパスワードの変更など。操作しなくても替わる |
| 要求が `login_required` で断られた | 接続が先に切れていて、知らせが届かなかった時など |

どちらも `endSession` に集まります。

[client/src/state/app.ts の endSession](../../../../ca-chat-app/blob/v0.1.0/client/src/state/app.ts#L186-L192)

```ts
  // endSession は、ログイン状態が無効になった時に、ログインを求める表示に替える(AUTH-26)。
  function endSession(): void {
    if (screen.kind !== 'home') return;
    // ログアウトの要求を送った後は、その結果を待つ。ログアウトした画面に、ログインが必要であることを示さないためである。
    if (screen.loggingOut) sessionEnded = true;
    else showSignIn('loginRequired');
  }
```

2つ目の確認は、要求ごとには書いていません。`createRequests` が1か所で見分け、残りだけを呼んだ側に渡します。

[client/src/state/request.ts の createRequests](../../../../ca-chat-app/blob/v0.1.0/client/src/state/request.ts#L43-L59)

```ts
// createRequests は、要求の結果を受け取る仕組みを作る。捨てた後の結果は、渡さない。ログイン状態を確かめられないことによる
// 拒否(AUTH-03)も、渡さずに、onLoginRequired を呼ぶ。
export function createRequests(onLoginRequired: () => void): Requests {
  let closed = false;
  return {
    ask(request, handle) {
      void withTimeout(request).then((outcome) => {
        if (closed) return;
        if (isLoginRequired(outcome)) onLoginRequired();
        else handle(outcome);
      });
    },
    close() {
      closed = true;
    },
  };
}
```

新しい要求を足しても、`ask` を通せば、ログインの終わりと、捨てた後の結果の扱いが付いてきます。

`loggingOut` の分岐は、自分でログアウトした場合のためです。サーバーは、ログアウトの応答より先に、接続を 4001 で閉じることがあります。そのまま従うと、自分でログアウトした人に「ログインが必要です」と出てしまいます。覚えておいて、応答を待ちます。

## まだ、していないこと

接続が切れた後に、つなぎ直す仕組みはありません。切れたことも画面に出ません。アプリを開き直すまで、新しいメッセージは届かないままです([WebSocket による配信](../03-server/03-websocket.md#まだしていないこと))。

つなぎ直す時は、切れていた間のメッセージを、履歴から補うことになるはずです。合わせる関数は、もう重なりを消せます(解釈)。

## なぜこうしたか

| 採らなかった案 | 理由 | 出所 |
|---|---|---|
| 状態の管理のライブラリを使う | 実行時の依存物を Svelte だけにする | [ADR-0002](../../../../ca-chat-app/blob/v0.1.0/docs/adr/0002-client-implementation.md)「決定」 |
| 履歴を先に取得してから、接続する | 間に保管されたメッセージが抜ける | ADR-0003「理由」 |
| 届いた順に並べる | 配信の順は、保管の順と同じとは限らない | ADR-0003「帰結」 |
| 相手を識別名で指す | 識別名は変わり、別の人が使うこともある | [仕様](../../../../ca-chat-app/blob/v0.1.0/docs/spec.md)の MSG-06 |

## つまずきやすい点

- **自分の送信が2つ見えない理由は、送信の側にはない。** `mergeMessages` が消しています。
- **`void withTimeout(…)` の `void`。** `Promise` を待たないことを、わざとだと示す書き方です。結果は `then` の中で扱います。
- **`state/` に `await` が見当たらない。** 手順は「送って、戻る」で終わり、続きは呼び戻しの関数に書いてあります。待つ間も、ほかの操作を受けるためです。続きの先頭で、今も同じ画面かを確かめます。
- **`conversation.conversationId` が `null` でも、異常ではない。** まだ成立していない会話です。
- **「完了できませんでした」の後に、メッセージが現れることがある。** サーバーは保管していて、配信で届いたのです。仕様どおりの動きです(MSG-08)。

## 次に読む資料

[多言語対応](04-i18n.md)
