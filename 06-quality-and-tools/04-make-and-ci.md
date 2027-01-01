# Make と GitHub Actions

## この資料で分かること

- `make check` の9つのターゲットと、その順の理由
- `Makefile` を読むための、いくつかの決まり
- プルリクエストで同じ検査を動かす方法
- 検査に失敗したものを、`main` に入れない仕組み

先に読む資料: [テストの道具](01-test-tools.md)、[静的な検査](02-static-analysis.md)、[Docker と Compose](03-docker-and-compose.md)

## 手順を、1つにまとめる

ここまでに、道具がいくつも出てきました。それぞれの動かし方を覚えるのは大変です。手元と GitHub の上で少しずつ違う動かし方をしていると、「手元では通ったのに」が起こります。

ca-chat-app は、すべてを `make check` の1つにまとめています([ADR-0006](../../../../ca-chat-app/blob/v0.1.0/docs/adr/0006-check-and-test-tools.md)「決定」)。

```mermaid
flowchart LR
  D["開発者の PC"] --> M["make check<br>Makefile"]
  G["GitHub Actions<br>check.yml"] --> M
  M --> C["compose.yaml<br>道具のコンテナ"]
```

## 9つのターゲット

[Makefile の check](../../../../ca-chat-app/blob/v0.1.0/Makefile#L17-L23)

```make
# api-doc のほかのターゲットは、ファイルを作らない。api-doc は、毎回、作り直す。ビルドの省略は、Docker のキャッシュに任せる。
.PHONY: check secrets lockfiles server-lint client-lint server-test client-test build external-refs e2e api-doc
# 並行の実行(-j)を指定されても、順を変えない。
.NOTPARALLEL:

# 検査を、テストとビルドより、先に実行する。
check: secrets lockfiles server-lint client-lint server-test client-test build external-refs e2e
```

| 順 | ターゲット | 行うこと | 時間 | 資料 |
|---|---|---|---|---|
| 1 | `secrets` | 履歴とファイルから、秘密らしい文字列を探す | 1秒 | [gitleaks](02-static-analysis.md#gitleaks-秘密をリポジトリに入れない) |
| 2 | `lockfiles` | ロックファイルがあることを確かめる | 1秒未満 | [ロックファイル](02-static-analysis.md#ロックファイル-同じものを入れる) |
| 3 | `server-lint` | 書式、誤りになりやすい書き方、層の決まり | 27秒 | [静的な検査](02-static-analysis.md#サーバー) |
| 4 | `client-lint` | 型、禁じた書き方、`import` の向き | 6秒 | [静的な検査](02-static-analysis.md#クライアント-禁じる書き方を自分で決める) |
| 5 | `server-test` | サーバーのテスト | 46秒 | [go test](01-test-tools.md#go-test) |
| 6 | `client-test` | クライアントのテスト | 2秒 | [Vitest](01-test-tools.md#vitest-時計を進める) |
| 7 | `build` | アプリ、配布物の検査、E2E テストのイメージを作る | 1秒 | [Dockerfile](03-docker-and-compose.md#dockerfile-段を分けて作る) |
| 8 | `external-refs` | 配布物が外を指していないことを確かめる | 1秒 | [配布物の検査](02-static-analysis.md#配布物が外を指していないこと) |
| 9 | `e2e` | ブラウザで全体を通す | 8秒 | [Playwright](01-test-tools.md#playwright-ブラウザを操作する) |

時間は、`v0.1.0` の写しで1回ずつ動かした値です(2027-01-02)。Docker のイメージと、ビルドの結果は、もう手元にありました。Go のキャッシュは空からです。何もない PC では、イメージの取得にもっとかかります。

**検査が先、テストとビルドが後**です。1つでも失敗すると、そこで止まります。書式のずれのために、テストの結果を46秒待たずに済みます。

`secrets` が最初なのは、順の中で最も急ぐものだからだと読めます(解釈)。秘密を含むコミットは、送る前に気付かなければ意味がありません。

## Makefile を読む

`make` は、`ターゲット: 先に行うもの` と、その下の命令(レシピ)を読んで動きます。

### .PHONY: ファイルではない、という印

`make` は、もともとファイルを作る道具です。`build` というターゲットは「`build` という名前のファイルを作る手順」と読まれます。同じ名前のファイルやディレクトリがあると、もうできていると判断して、何もしません。

`.PHONY` の行を消した写しを、`build` と `e2e` というディレクトリのある場所で動かすと、こうなりました。

```text
make: 'build' is up to date.
make: 'e2e' is up to date.
```

テストをしていないのに、成功に見えます。`.PHONY` に挙げたものは、ファイルの有無に関わらず、いつも実行されます([GNU Make の文書](https://github.com/mirror/make/blob/master/doc/make.texi)「Phony Targets」)。ca-chat-app には `e2e/` というディレクトリがあるので、この印は飾りではありません。

GNU Make の文書は、公式のサイトに接続できなかったので、GitHub にある写しの原文を読みました(2027-01-02。以下も同じ)。

### .NOTPARALLEL: 順を守らせる

`make -j` と指定すると、複数のターゲットが同時に動きます。速くなりますが、`server-test` と `e2e` は同じ `postgres-test` を使うので、片方が消したデータベースを、もう片方が使うことになりかねません。`.NOTPARALLEL` は、`-j` があっても1つずつ動かします。

### 後始末をしても、失敗を忘れない

[Makefile の server-test](../../../../ca-chat-app/blob/v0.1.0/Makefile#L48-L52)

```make
# サーバー: 自動テスト。テストのための PostgreSQL(postgres-test)は、go のサービスが、起動を待つ。
# 終わった後に、成否に依らず、止めて、消す。
# 前の結果を、使わない(-count=1)。保管に触れるテストを、毎回、新しい PostgreSQL に対して、実行するためである。
server-test:
	$(ONCE) go go test -race -count=1 ./...; status=$$?; $(RM_PG); exit $$status
```

この1行には、工夫が3つ入っています。

1. **`;` でつなぐ。** `make` は、レシピの行ごとに新しいシェルを起動し、失敗した行で止まります。後始末を次の行に書くと、テストが落ちたときに実行されません。
2. **`status=$$?` で覚える。** `$?` は、直前の命令の結果です。後始末の命令が成功すると上書きされるので、先に取っておきます。`$$` と重ねるのは、`make` にとって `$` が変数の印だからです。シェルには `$` が1つだけ渡ります。
3. **`exit $$status` で返す。** これがないと、後始末の成功が、この行の結果になります。

小さな `Makefile` で、3通りを比べました。どれも、中の命令は失敗します。

| 書き方 | 後始末 | `make` の結果 |
|---|---|---|
| 次の行に書く | されない | 失敗 |
| `;` でつなぐだけ | される | **成功** |
| 結果を覚えて返す | される | 失敗 |

2行目が最も危険です。テストが落ちても、検査が通ります。

### 同じ準備を、2度しない

`external-refs` と `e2e` は、どちらも `build` を先に行うものとして挙げています。`make e2e` だけを動かしても、先にビルドされます。`make check` で通して動かすと、`build` は1度しか実行されません。`make` は、1回の実行の中で、済んだターゲットをくり返さないためです。

`make -n check` と打つと、実行せずに、命令だけを順に表示します。`Makefile` を読むときに便利です。

### check に入っていないもの

`make api-doc` は、検査ではなくドキュメントを作る命令です。`make check` には含めません([API のドキュメントを作る道具](05-api-doc-generator.md))。

## プルリクエストで動かす

手元の `make check` は、動かし忘れることがあります。コミットの時にも動きません。そこで、プルリクエストでは GitHub Actions が同じものを動かします。

GitHub Actions は、リポジトリの出来事をきっかけに、用意された機械(ランナー)で命令を実行する仕組みです。手順は `.github/workflows/` に書きます。

[.github/workflows/check.yml の、きっかけと権限](../../../../ca-chat-app/blob/v0.1.0/.github/workflows/check.yml#L13-L28)

```yaml
on:
  pull_request:

# リポジトリの内容を、読むだけである。
permissions:
  contents: read

# 同じプルリクエストに、新しいコミットが来たら、古い実行を、取り消す。
concurrency:
  group: check-${{ github.ref }}
  cancel-in-progress: true

jobs:
  check:
    runs-on: ubuntu-26.04
    timeout-minutes: 30
```

- **`pull_request`**: プルリクエストを作ったときと、コミットを足したときに動きます。
- **`permissions`**: 読む権限だけを渡します。中で動く道具が、リポジトリを書き換えることはできません。
- **`concurrency`**: 新しいコミットが来たら、古い実行を取り消します。もう要らない結果を待ちません。

### 調べるのは、合わせた後の姿

きっかけが `pull_request` のとき、取り出されるのはブランチそのものではなく、**`main` に合わせた後の姿**です([Events that trigger workflows](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#pull_request)。この節の GitHub の文書は、2027-01-02 に確認)。自分のブランチだけでは通っても、`main` の新しい変更と合わせると壊れる場合に気付けます。

### 文書だけの変更は、短く済ませる

[.github/workflows/check.yml の、文書だけかの判定](../../../../ca-chat-app/blob/v0.1.0/.github/workflows/check.yml#L38-L50)

```yaml
      # 変更が、文書(.md)だけかどうかを、判定する。HEAD は、マージ先に、プルリクエストを重ねたコミットであり、
      # その1つ目の親(HEAD^1)が、マージ先である。この2つの差が、プルリクエストの変更に当たる。
      # 判定に失敗した場合は、このジョブが、失敗で終わる(検査を、実行せずに通さない)。
      - name: 変更が、文書だけかどうかを判定する
        id: changes
        run: |
          files=$(git diff --name-only HEAD^1 HEAD)
          echo "$files"
          if [ -n "$files" ] && ! echo "$files" | grep -qv '\.md$'; then
            echo "docs_only=true" >> "$GITHUB_OUTPUT"
          else
            echo "docs_only=false" >> "$GITHUB_OUTPUT"
          fi
```

`HEAD` は合わせた後のコミットなので、1つ目の親(`HEAD^1`)は `main` です。この2つの差が、プルリクエストの変更になります。すべてが `.md` なら、`docs_only=true` を後の手順に渡します。

[.github/workflows/check.yml の、実行の分かれ目](../../../../ca-chat-app/blob/v0.1.0/.github/workflows/check.yml#L59-L65)

```yaml
      - name: 検査とテスト(make check)
        if: steps.changes.outputs.docs_only != 'true'
        run: make check

      - name: 秘密を含めないことの確認だけ(make secrets。変更が、文書だけの場合)
        if: steps.changes.outputs.docs_only == 'true'
        run: make secrets
```

文書だけのときも、秘密の検出は動かします。秘密は、文書にも書けてしまうためです。

`files` が空のときは、文書だけとはみなさず、全部を動かします。判定の命令そのものが失敗すれば、ジョブが失敗します。**迷ったら、多く調べる側に倒す**作りです(解釈)。

実際の所要時間は、次のとおりでした(`gh run view` で読んだ、2027-01-02)。

| プルリクエスト | `check` のジョブ |
|---|---|
| コードを含む(2027-01-01) | 3分14秒 |
| 文書だけ(2026-12-30) | 13秒 |

### なぜ、paths-ignore を使わないのか

GitHub Actions には、変わったファイルによって実行しない指定(`paths-ignore`)があります。1行で済みそうです。

しかし `check` は、マージに必須の確認に指定されています。この指定で実行されなかった確認は「待っている」状態のまま残り、マージできなくなります([Troubleshooting required status checks](https://docs.github.com/en/pull-requests/collaborating-with-pull-requests/collaborating-on-repositories-with-code-quality-features/troubleshooting-required-status-checks))。だから、ジョブは必ず動かし、**中の手順を選ぶ**形にしています。

### 外から来るものを、信じすぎない

[.github/workflows/check.yml の actions/checkout](../../../../ca-chat-app/blob/v0.1.0/.github/workflows/check.yml#L30-L36)

```yaml
      # アクションの版は、コミットで固定する(v7.0.1)。
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1
        with:
          # 秘密を含めないことの確認(make secrets)が、リポジトリの履歴を検査するため、すべての履歴を取得する。
          fetch-depth: 0
          # 取得に使う認証情報を、作業の場所に残さない。
          persist-credentials: false
```

- **版を、コミットの識別子で指定する。** `@v7` のようなタグは、後から別の中身に付け替えられます。コミットの識別子は、中身から決まるので、付け替えられません。GitHub の文書も勧めています([Secure use reference](https://docs.github.com/en/actions/reference/security/secure-use))。`3d3c42e…` が `v7.0.1` であることは、`gh` で確かめました(2027-01-02)。
- **`fetch-depth: 0`**: 既定では、最新の1つしか取り出しません。gitleaks が履歴を読むので、全部を取り出します。
- **`persist-credentials: false`**: 取り出しに使った認証情報を、作業の場所に残しません。

同じ GitHub の文書は、依存する action 全体を固定する lockfile の仕組みを、今は最も強い守りとして挙げています。ca-chat-app は使っていません。

### パスワードは、その場で作る

テスト用の PostgreSQL にも、パスワードが要ります。

[.github/workflows/check.yml の、パスワードと環境ファイル](../../../../ca-chat-app/blob/v0.1.0/.github/workflows/check.yml#L52-L57)

```yaml
      # テストのための PostgreSQL のパスワード。実行のたびに、乱数から作り、実行ごとの、一時的な場所に置く。
      # 値は、この実行の中だけで使い、リポジトリにも、ログにも、残さない。
      - name: パスワードのファイルと、環境ファイルを作る
        run: |
          sh scripts/new-pg-password.sh "$RUNNER_TEMP/ca-chat-app/pg-password"
          echo "CHAT_PG_PASSWORD_FILE=$RUNNER_TEMP/ca-chat-app/pg-password" > .env
```

手元と同じスクリプトで、実行のたびに新しく作ります。GitHub に秘密を登録しないので、漏れるものもありません。ランナーが消えれば、パスワードも消えます。

手元の準備の手順を変えたら、ここも変えます。`check.yml` に検査の中身は書いていませんが、準備の形だけは写しを持っています。

## マージを止めるのは、GitHub の設定

検査が失敗しても、それだけではマージは止まりません。止めるのは、リポジトリの設定です。`gh` で読むと、`main` には次の規則がありました(2027-01-02)。

| 規則 | 効果 |
|---|---|
| 必須の確認に `check` を指定 | 成功するまでマージできない |
| プルリクエストを必須にする | `main` へ直接送れない |
| 強制的な書き換えと、削除を禁じる | 履歴を消せない |

この設定は、リポジトリのファイルには現れません。誰かが外しても、検査では気付けません(ADR-0006「帰結」)。

## なぜこうしたか

| 採らなかった案 | 理由 |
|---|---|
| 手順をシェルスクリプトで書く | 一部だけを動かすのに、引数の扱いを自分で書くことになる |
| コミットの時に動かす | 開発者の判断 |
| 検査の中身を、`check.yml` に書く | 手元と GitHub で、中身が2つになる。検査を変えるたびに、両方を直すことになる |
| GitHub では動かさない | 動かし忘れたものが、`main` に入るのを防げない |
| 文書だけでも、全部を動かす | 文書は、コードにも配布物にも入らない |

出所は、ADR-0006「検討した代替案」「理由」です。

## つまずきやすい点

- **`make` の字下げは、タブ。** 空白で字下げすると `missing separator` という誤りになります。
- **手元で通っても、GitHub で落ちることがある。** 作業中のファイルは手元にしかありません。コミットし忘れると、GitHub では「ファイルがない」ことになります。
- **途中で止まったら、そのターゲットだけを動かす。** `make server-lint` のように単独で動かせます。直した後に、全体を通します。
- **CI の機械の Docker と `make` の版は、固定されていない。** ランナーのイメージが決めます(ADR-0006「帰結」)。
- **`.github/workflows/` には、`check.yml` のほかに `relay*.yml` もある。** 検査ではなく、開発の工程をつなぐ仕組みです。[AI との開発](../07-development-process/02-working-with-ai.md#リレー-工程を承認でつなぐ)で扱います。

## 次に読む資料

[API のドキュメントを作る道具](05-api-doc-generator.md)
