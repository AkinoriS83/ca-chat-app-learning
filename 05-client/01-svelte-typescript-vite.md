# Svelte、TypeScript、Vite

## この資料で分かること

- 3つの道具が、それぞれ何を受け持つか
- Svelte の部品の読み方と、`$` で始まる語の意味
- TypeScript の設定が、どんな誤りを見つけるか
- ビルドが何を作り、何を確かめないか

先に読む資料: [システムの全体像](../01-overview/02-system-overview.md)

HTML、CSS、JavaScript の基本は知っている前提です。Svelte の書き方は、このクライアントを読むのに要るものだけを説明します。

## 3つの道具の分担

ブラウザが読めるのは、HTML、CSS、JavaScript だけです。`client/src/` にある `.svelte` と `.ts` は、そのままでは動きません。

| 道具 | 受け持つこと | 実行時に残るか |
|---|---|---|
| Svelte | 画面の部品を、状態が変わった所だけを書き換える JavaScript に直す | 実行時の部分が残る |
| TypeScript | 値の型を書けるようにし、食い違いを見つける | 残らない。型は消える |
| Vite | たくさんのファイルをまとめ、配れる形にする | 残らない |

```mermaid
flowchart LR
  S["client/src/<br>.svelte、.ts、.css"] --> V["Vite<br>(Svelte も変換)"]
  V --> D["dist/<br>HTML 1、JS 1、CSS 1"]
  D --> G["Go のサーバーが配る"]
  S -.-> C["svelte-check<br>型の検査"]
  S -.-> E["ESLint<br>書き方の検査"]
```

点線の2つは検査です。配るものは作りません。

実行時に使う依存物は Svelte だけです。通信や日時の表示には、ブラウザの機能を使います([ADR-0002](../../../../ca-chat-app/blob/v0.1.0/docs/adr/0002-client-implementation.md)「決定」)。

## Svelte の部品を読む

### 1つのファイルに、3つの部分

申し込みの画面は、39行のファイル1つです。登録とパスワードの再設定が、同じ部品を使います。

[client/src/ui/Application.svelte の、プログラムの部分](../../../../ca-chat-app/blob/v0.1.0/client/src/ui/Application.svelte#L1-L16)

```svelte
<script lang="ts">
  // 申し込みの画面。登録(AUTH-08)か、再設定(AUTH-28)を申し込む。ログインの画面へ、戻れる(AUTH-23)。
  import type { App } from '../state/app';
  import type { ApplicationScreen } from '../state/screens';
  import Field from './Field.svelte';
  import type { Texts } from './texts/texts';

  let { app, screen, t }: { app: App; screen: ApplicationScreen; t: Texts } = $props();

  let texts = $derived(t.applications[screen.purpose]);

  function submit(event: SubmitEvent): void {
    event.preventDefault();
    app.apply();
  }
</script>
```

[同じファイルの、画面の部分](../../../../ca-chat-app/blob/v0.1.0/client/src/ui/Application.svelte#L18-L37)

```svelte
<section class="panel stack" aria-labelledby="application">
  <h1 id="application">{texts.heading}</h1>
  <form class="stack" onsubmit={submit}>
    <Field
      label={t.contact}
      kind="contact"
      autocomplete="email"
      value={screen.contact}
      readonly={screen.busy}
      oninput={(contact) => app.setApplicationContact(contact)}
    />
    <button type="submit" disabled={screen.busy}>{texts.submit}</button>
    {#if screen.accepted}
      <p role="status">{texts.accepted}</p>
    {/if}
    {#if screen.notice !== null}
      <p class="notice" role="alert">{t.notices[screen.notice]}</p>
    {/if}
  </form>
</section>
```

- `<script>` の中がプログラムです。
- その下が画面の部分です。HTML に `{…}` と `{#if …}` を足した書き方をします。
- `<style>` を置けば、見た目も同じファイルに書けます。この部品には要らないので、ありません。

画面の部分の `{…}` には、JavaScript の式を書きます。値が変わると、Svelte が**その箇所だけ**を書き換えます。どこを書き換えるかを、自分で書く必要はありません。

### rune という、特別な語

`$props` や `$derived` のように `$` で始まる語は、関数に見えますが、`import` がありません。rune と呼ばれる、Svelte の文法の一部です([Svelte「What are runes?」](https://svelte.dev/docs/svelte/what-are-runes)。この資料での Svelte の文書の参照は、2027-01-02 に確認)。

| rune | 意味 | このクライアントでの使い道 |
|---|---|---|
| `$props()` | 親の部品から渡された値 | ほぼすべての部品 |
| `$state(…)` | 変わると、画面も変わる値 | 画面の要素への参照。[watch](03-state-and-realtime.md#画面へ伝える-watch) では、近い仲間の `$state.raw` |
| `$derived(…)` | ほかの値から計算する値。元が変わると計算し直される | 状態から、示すものを選ぶ |
| `$effect(…)` | 値が変わった後に行う処理 | ページの題、スクロールの位置 |
| `$effect.pre(…)` | 画面を書き換える前に行う処理 | 書き換える前の位置を測る |

**なぜ `$derived` が要るのか。** 部品の `<script>` は、部品が作られた時に1度しか動かないためです([Svelte「$derived」](https://svelte.dev/docs/svelte/$derived))。`let texts = t.applications[screen.purpose]` とだけ書くと、表示言語が替わって `t` が別のものになっても、`texts` は最初の値のままです。

このクライアントの部品には、データを入れる `$state` がほとんどありません。入力された文字も、会話も、部品の外の `state/` が持つためです。

Svelte には、rune より前の書き方もあります。インターネットの記事では、`export let` や `$:` をよく見かけます。ここでは設定で新しい書き方だけに限っています([svelte.config.js](../../../../ca-chat-app/blob/v0.1.0/client/svelte.config.js#L2-L6))。

### 値は下へ、操作は上へ

`Application` は、`screen.contact` を入力欄に示します。文字が打たれると、自分では覚えずに `app.setApplicationContact(…)` を呼びます。呼ばれた側が状態を改め、新しい `screen` が部品に降りてきます。

```mermaid
flowchart LR
  A["状態<br>state/app.ts"] -->|"screen を渡す"| B["部品<br>Application"]
  B -->|"app.setApplicationContact"| A
```

Svelte には、入力欄と変数を双方向に結ぶ `bind:value` もあります。使わないのは、値を改める道を1つにするためです(解釈)。応答を待つ間は書き換えを受け付けない、といった決まりを `state/` の1か所に置けます。

入力欄は [Field.svelte](../../../../ca-chat-app/blob/v0.1.0/client/src/ui/Field.svelte) にまとめてあります。

[client/src/ui/Field.svelte の、プログラムの部分](../../../../ca-chat-app/blob/v0.1.0/client/src/ui/Field.svelte#L17-L24)

```svelte
  let { label, kind = 'text', value, rule, error, oninput, ...rest }: Props = $props();

  const id = $props.id();
  let describedBy = $derived(
    [rule === undefined ? [] : [`${id}-rule`], error === undefined ? [] : [`${id}-error`]].flat().join(' '),
  );
  let verbatim = $derived(kind === 'contact' || kind === 'handle');
</script>
```

- `...rest` は、名前を挙げなかった残りの値です。`autocomplete` や `readonly` が入り、そのまま `<input>` に渡ります。
- `$props.id()` は、部品1つずつに違う値を作ります。`<label>` と `<input>` を結ぶのに使います。同じ部品をいくつ置いても、重なりません。
- `describedBy` は、入力の条件と、誤りの理由を、入力欄に結び付ける値です。画面を読み上げる道具が、入力欄と一緒に読めるようになります。

### くり返しと、鍵

[client/src/ui/home/Messages.svelte の、メッセージの並び](../../../../ca-chat-app/blob/v0.1.0/client/src/ui/home/Messages.svelte#L100-L111)

```svelte
    <ol aria-label={t.messages}>
      {#each messages as message (message.position)}
        <li class={{ mine: message.senderId === me.id }}>
          <p class="heading">
            <span class="sender">{senderName(message.senderId)}</span>
            <time class="muted" datetime={message.sentAt}>{t.dateTime(message.sentAt)}</time>
          </p>
          <!-- 本文は、文字としてだけ示し、改行を保つ(MSG-18)。 -->
          <p class="body">{message.body}</p>
        </li>
      {/each}
    </ol>
```

`(message.position)` が鍵です。1件ずつを見分ける値で、途中に1件入ると、Svelte はその1件の要素だけを差し込みます。鍵がないと、末尾に要素を足し、途中の中身を順に書き換えていきます([Svelte「{#each ...}」](https://svelte.dev/docs/svelte/each)「Keyed each blocks」)。

逆に、わざと全部を作り直す書き方もあります。

[client/src/ui/home/Home.svelte の、開いている会話](../../../../ca-chat-app/blob/v0.1.0/client/src/ui/home/Home.svelte#L25-L30)

```svelte
  {#if view.conversation !== null}
    <!-- 会話を開くたびに、作り直す。同じ会話を開き直した場合も、最新のメッセージを見せるためである。 -->
    {#key view.conversation.generation}
      <Conversation {chat} conversation={view.conversation} me={screen.me} {t} />
    {/key}
  {/if}
```

`{#key 値}` は、値が変わると、中の部品を捨てて作り直します。`generation` は、会話を開くたびに1つ進む数です。同じ会話を開き直した時も作り直すので、スクロールの位置が最新のメッセージから始まります。

### 画面の外を変える: `$effect`

ページの題は、部品の画面の部分には含まれません。

[client/src/ui/App.svelte の、題と言語の指定](../../../../ca-chat-app/blob/v0.1.0/client/src/ui/App.svelte#L22-L31)

```svelte
  // 表示言語が変わるたびに、文言の一覧を選び直す(ADR-0016)。画面の部品は、作り直さない。
  const watchedLanguage = watch(() => language.get(), (listener) => language.subscribe(listener));
  let current = $derived(watchedLanguage.current);
  let t = $derived(textsFor(current));

  // 画面の題と、画面が、どの言語で書かれているかの指定(LNG-05)。
  $effect(() => {
    document.title = t.title;
    document.documentElement.lang = current;
  });
```

`$effect` は、中で読んだ値を覚えておき、どれかが変わるともう1度動きます。「何に反応するか」を別に書く必要はありません。

その代わり、読んだだけで反応してしまいます。反応したくない値は `untrack(…)` の中で読みます。

### 書き換えの前と後

過去のメッセージを読み込むと、並びの上に最大50件が加わります。何もしなければ、読んでいたメッセージは下へ押し出されます。

[client/src/ui/home/Messages.svelte の、位置を測って戻す処理](../../../../ca-chat-app/blob/v0.1.0/client/src/ui/home/Messages.svelte#L56-L72)

```svelte
  // 並びの高さを変えうるものが、変わった時だけ、測り、戻す。本文の入力では、行わない。
  function track(): void {
    void [messages, hasMore, sending, me, partner, t];
  }

  $effect.pre(() => {
    track();
    before = untrack(measure);
  });

  $effect(() => {
    track();
    // 自分の送信の完了は、待っている状態から、理由を示さずに終わったことで見分ける。
    const sent = wasSending && !sending && untrack(() => conversation.sendNotice) === null;
    wasSending = sending;
    untrack(() => restore(sent ? { kind: 'bottom' } : before));
  });
```

1. `$effect.pre` が、書き換えの**前**に、見えている一番上のメッセージの位置を測る。
2. Svelte が並びを書き換える。
3. `$effect` が、書き換えの**後**に、同じメッセージが同じ高さに来るようにスクロールする。

下端まで読んでいた人には、測った高さの代わりに、いつも下端を見せます。

`track()` は、値を並べて読むだけの関数です。「並びの高さを変えうるものが変わったら動く」という条件を、読むことで伝えています。本文の入力(`draft`)は並べていないので、1文字ごとに測り直すことはありません。

`before` と `wasSending` が `$state` でないのは、画面に示さない、処理のための控えだからです。

### 見た目は、部品の中だけに効く

`<style>` に書いた `.frame` は、`Messages.svelte` と `ConversationList.svelte` の両方にあります。ぶつからないのは、Svelte が部品ごとの目印のクラスを付けるためです([Svelte「Scoped styles」](https://svelte.dev/docs/svelte/scoped-styles))。

全体に効くものは [app.css](../../../../ca-chat-app/blob/v0.1.0/client/src/ui/app.css) に置きます。色に名前を付けているのも、このファイルです。

## TypeScript の設定を読む

[client/tsconfig.json の、検査に関わる設定](../../../../ca-chat-app/blob/v0.1.0/client/tsconfig.json#L7-L13)

```json
    "types": ["svelte", "vite/client"],
    "strict": true,
    "noUncheckedIndexedAccess": true,
    "verbatimModuleSyntax": true,
    "isolatedModules": true,
    "skipLibCheck": true,
    "noEmit": true
```

| 設定 | 効果 |
|---|---|
| `strict` | 厳しい検査をまとめて有効にする。`null` かもしれない値を、確かめずに使うと誤りになる |
| `noUncheckedIndexedAccess` | 配列から取り出した値を「ないかもしれない」とみなす |
| `verbatimModuleSyntax` | 型だけを使う `import` に `import type` を求める |
| `isolatedModules` | 1ファイルずつ変換する道具(Vite など)で困る書き方を知らせる |
| `noEmit` | 検査だけを行い、JavaScript は作らない。作るのは Vite |

出所は [TSConfig Reference](https://www.typescriptlang.org/tsconfig/) です(2027-01-02 に確認)。

### 配列の先頭は、ないかもしれない

[client/src/state/conversation.ts の、最も古いメッセージ](../../../../ca-chat-app/blob/v0.1.0/client/src/state/conversation.ts#L194-L196)

```ts
    // 示しているうちの、最も古いメッセージの順序を、起点とする。
    const oldest = conversation.messages[0];
    if (oldest === undefined) return;
```

`if` の行を消して検査すると、後で `oldest.position` を読む箇所が次の誤りになりました(2027-01-02)。

```text
Error: 'oldest' is possibly 'undefined'.
```

`noUncheckedIndexedAccess` がなければ、`messages[0]` は必ず `Message` だとみなされます。並びが空の時に、利用者の画面で初めて止まります。

### 印で見分ける型

画面の状態は、種類ごとに違う形をしています。

[client/src/state/screens.ts の Screen](../../../../ca-chat-app/blob/v0.1.0/client/src/state/screens.ts#L89-L99)

```ts
// Screen は、示す画面。画面が替わると、前の画面が持っていた情報は、残らない。
// checking は、確かめている間、incomplete は、アプリを開く手順が、完了しなかった場合である。
export type Screen =
  | { kind: 'checking' }
  | { kind: 'incomplete' }
  | SignInScreen
  | ApplicationScreen
  | RegisterScreen
  | ResetScreen
  | ConfirmContactScreen
  | HomeScreen;
```

どの形も `kind` を持ちます。`screen.kind === 'signIn'` と確かめた先では、TypeScript は `screen` を `SignInScreen` とみなします。`login` を読めるのは、確かめた後だけです。この形は、判別できる共用体(discriminated union)と呼ばれます([TypeScript Handbook「Narrowing」](https://www.typescriptlang.org/docs/handbook/2/narrowing.html#discriminated-unions)。2027-01-02 に確認)。

「ログインの画面なのに、会話が入っている」という状態は、書けません。`isLoggedIn`、`isLoading`、`hasError` のような印をいくつも並べると、あり得ない組み合わせができてしまいます(解釈)。

**種類を増やした時にも働きます。** 写しに `{ kind: 'offline' }` を足して、`App.svelte` を直さずに検査すると、誤りが出ました。

```text
/app/src/ui/App.svelte:70:32
Error: Type 'ConfirmContactScreen | { kind: "offline"; }' is not assignable to type 'ConfirmContactScreen'.
```

`App.svelte` は最後を `{:else}` で受けていて、残った種類を `ConfirmContact` に渡します。残りが1種類でなくなると、型が合わなくなるわけです。

サーバーの Go には、この形の型がありません。[種類を整数の定数で表し](../02-clean-architecture/04-ports.md#満たさなかった結果はエラーではなく種類で返す)、扱い漏れはテストとレビューで見つけます。

### 型は、実行時には何もしない

TypeScript の型は、ビルドで消えます。サーバーから届いた JSON に `as Message` と書いても、本当にその形かは確かめられません。そのため、届いた値は[自分で確かめて](02-client-structure.md#届いたものは確かめてから使う)から型を付けます。

## Vite が作るもの

設定は、これだけです。

[client/vite.config.ts](../../../../ca-chat-app/blob/v0.1.0/client/vite.config.ts#L1-L11)

```ts
import { svelte } from '@sveltejs/vite-plugin-svelte';
import { defineConfig } from 'vitest/config';

// 配布物は、すべてを、ビルドの時点でまとめる。実行時に、第三者の配信元から、取得しない(ADR-0002)。
export default defineConfig({
  plugins: [svelte()],
  test: {
    include: ['src/**/*.test.ts'],
    environment: 'node',
  },
});
```

入口は [index.html](../../../../ca-chat-app/blob/v0.1.0/client/index.html) です。中の `<script src="/src/main.ts">` から `import` をたどり、使うものを集めます。`v0.1.0` をビルドすると、次の3つができました(2027-01-02)。

```text
✓ 154 modules transformed.
dist/index.html                   0.38 kB │ gzip:  0.25 kB
dist/assets/index-Cz0ReIzn.css    4.97 kB │ gzip:  1.47 kB
dist/assets/index-D1PjTovV.js   105.58 kB │ gzip: 34.71 kB
```

Node.js が要るのは、ビルドの時だけです。実行用のイメージには入りません。Go のサーバーが、できた3つのファイルを配ります([HTTP の API](../03-server/02-http-api.md#画面のファイルを配る))。

### 名前に、中身から作った文字が入る

`D1PjTovV` は、ファイルの中身から作られます。写しで英語の文言を1行だけ消してビルドすると、こうなりました。

| ファイル | 元 | 1行消した後 |
|---|---|---|
| CSS | `index-Cz0ReIzn.css` | `index-Cz0ReIzn.css` |
| JavaScript | `index-D1PjTovV.js` | `index-DoLG_9gl.js` |

中身が変わらなければ名前も変わらず、変われば別の名前になります。ブラウザに長く保たせてよいのは、このためです([Cache-Control](../03-server/02-http-api.md#cache-control-保たせるか保たせないか))。

### ビルドは、型を確かめない

上の表の「1行消した」写しは、型の検査では誤りになります。英語の文言が1つ欠けているからです。それでも `vite build` は成功しました。

Vite は型を取り除くだけで、検査はしません。検査は別に実行するように、と Vite の文書にもあります([Vite「Features」](https://vite.dev/guide/features.html)「Transpile Only」。2027-01-02 に確認)。1ファイルずつ変換すれば速く、型の検査には全体を読む必要があるためです。

| 命令 | 見つけるもの |
|---|---|
| `npm run build` | 構文の誤り、見つからないファイル |
| `npm run check` | 型の食い違い。`.svelte` の中も見る |
| `npm run lint` | 禁じた書き方と、`import` の向き |
| `npm run test` | 手順の誤り |

`make check` は、4つすべてを実行します。「画面が動いたから型も合っている」とは言えません。

## なぜこうしたか

| 採らなかった案 | 理由 | 出所 |
|---|---|---|
| React、Vue など | 開発者の要求が Svelte だった。比較はしていない | [ADR-0002](../../../../ca-chat-app/blob/v0.1.0/docs/adr/0002-client-implementation.md)「検討した代替案」 |
| フレームワークを使わない | 状態の変化を画面に反映する処理を、自分で書くことになる | 同上 |
| SvelteKit を加える | サーバー側で画面を作る仕組みと、経路の仕組みを使わない | 同上 |
| TypeScript の最新(7系)を使う | 検査の道具(typescript-eslint)が、まだ対応していなかった | 同「帰結」 |
| 画面の開発用のサーバー(Vite の機能)を使う | 起動の形が2つになる | [ADR-0007](../../../../ca-chat-app/blob/v0.1.0/docs/adr/0007-local-development-environment.md) |

最後の行の代償として、画面を直すたびに `docker compose up -d --build` が要ります。

## つまずきやすい点

- **`.svelte` の外では rune を使えない。** 使えるのは `.svelte`、`.svelte.ts`、`.svelte.js` です。`watch.svelte.ts` という名前の理由です。
- **`$effect` が動かない時は、何を読んでいるかを見る。** 前に動いた時に読んだ値にだけ反応します。`if` の中で読む値は、その枝を通った時しか数えられません。`setTimeout` の中で読んだ値も対象外です。
- **`class={{ mine: … }}` は、条件付きのクラス。** 値が真の時だけ、`mine` が付きます。
- **`onclick` は小文字で、コロンがない。** `on:click` は、rune より前の書き方です。
- **`<script type="module" src="/src/main.ts">` は、配布物では別の名前になっている。** ビルドが `index.html` を書き換えます。

## 次に読む資料

[クライアントの分け方](02-client-structure.md)
