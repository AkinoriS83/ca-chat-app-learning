# Docker と Compose

## この資料で分かること

- 1つの `Dockerfile` から、目的の違う4つのイメージを作る方法
- 実行用のイメージに、実行ファイルと画面のファイルしか入っていない理由
- 起動用と検査用のコンテナを、1つの `compose.yaml` に同居させる方法
- パスワードの渡し方と、外から届かないようにする指定

先に読む資料: [システムの全体像](../01-overview/02-system-overview.md)

## なぜ、コンテナの中で行うのか

ca-chat-app の開発に要るのは、Docker、Git、`make` だけです。Go も Node.js も PostgreSQL も、PC に入れません([ADR-0007](../../../../ca-chat-app/blob/v0.1.0/docs/adr/0007-local-development-environment.md)「決定」)。

コンテナは、ほかから切り離した場所で動くプロセスです。イメージは、その中で使うファイル一式と、動かし方をまとめたものです。イメージの版を書いておけば、誰の PC でも、GitHub の上でも、同じ版の道具が動きます。

版は、`golang:1.27.5-bookworm` のように細かく書きます。`latest` は使いません。昨日と今日で、中身が変わることがあるためです。

## Dockerfile: 段を分けて作る

ビルドには、コンパイラーや、200近い依存物が要ります。動かすときには要りません。そこで、作る場所と動かす場所を分けます。1つの `Dockerfile` に `FROM` を何度も書くと、それぞれが**段**(stage)になります([Multi-stage builds](https://docs.docker.com/build/building/multi-stage/)。この資料の Docker の文書は、2027-01-02 に確認)。

```mermaid
flowchart LR
  CD["client-deps<br>Node.js と依存物"] --> CB["client-build<br>dist を作る"]
  SB["server-build<br>実行ファイルを<br>作る"] --> RT["runtime<br>17.5MB"]
  CB --> RT
  SB --> E2["e2e<br>2.62GB"]
  CB --> E2
```

矢印は「左でできたものを、右が使う」ことを表します。

| 段 | 使う所 |
|---|---|
| `client-deps` | `make client-lint`、`make client-test` |
| `client-build` | `make external-refs` |
| `runtime` | `docker compose up` |
| `e2e` | `make e2e` |

指定した段に要らない段は、作られません。`runtime` を作るときに、大きな Playwright のイメージは出てきません。

E2E テストと実行用のイメージは、**同じ段でできた、同じファイル**を使います。テストしたものと動かすものが、別々にビルドされることはありません。

### 変わりにくいものを、先に置く

[Dockerfile の client-deps](../../../../ca-chat-app/blob/v0.1.0/Dockerfile#L5-L9)

```dockerfile
FROM node:26.15.1-bookworm-slim AS client-deps
WORKDIR /app
COPY client/package.json client/package-lock.json client/.npmrc ./
RUN npm ci --no-audit --no-fund
COPY client/ ./
```

なぜ `COPY` が2回あるのでしょうか。Docker は、命令ごとの結果を覚えておき、入力が同じなら使い回します。1つの命令をやり直すと、その段の後ろの命令も、すべてやり直します([Docker build cache](https://docs.docker.com/build/cache/))。

画面のコードは毎日変わりますが、依存物はめったに変わりません。先にロックファイルだけを写して `npm ci` を済ませておけば、コードを変えても、依存物の取得は使い回されます。サーバーの段も、`go.mod` と `go.sum` を先に写す同じ形です。

写しで1か所ずつ変えて、ビルドし直しました(2027-01-02)。

| 変えたもの | やり直した命令 | 使い回したもの |
|---|---|---|
| 何も変えない | なし | すべて |
| `client/src/main.ts` | コードの `COPY`、`npm run build`(1.2秒)。配布物が変われば、実行用の段も | `npm ci`、サーバーのすべて |
| `server/cmd/server/main.go` | コードの `COPY`、`go build`(7.0秒)、実行用の段 | `go mod download`、クライアントのすべて |
| `docs/spec.md` | なし | すべて |

最後の行は、[.dockerignore](../../../../ca-chat-app/blob/v0.1.0/.dockerignore) の働きです。`docs` や `.git` を、ビルドに渡す内容から除いています。`.env` も除いているので、ビルドの中には入りません。

### 何も入っていない所に置く

[Dockerfile の、サーバーのビルドと実行用の段](../../../../ca-chat-app/blob/v0.1.0/Dockerfile#L15-L30)

```dockerfile
# --- サーバーのビルド。C言語の実行環境に依らない実行ファイルを作る。
FROM golang:1.27.5-bookworm AS server-build
WORKDIR /src
COPY server/go.mod server/go.sum ./
RUN go mod download
COPY server/ ./
RUN CGO_ENABLED=0 go build -trimpath -o /out/server ./cmd/server

# --- 実行用。実行ファイルと、端末の配布物だけを置く。追加の実行環境は、要らない。
FROM scratch AS runtime
COPY --from=server-build /out/server /server
COPY --from=client-build /app/dist /dist
# 管理者でない利用者で動かす。
USER 65532:65532
EXPOSE 8080
ENTRYPOINT ["/server"]
```

`scratch` は、**空のイメージ**です([Base images](https://docs.docker.com/build/building/base-images/))。できたイメージの中身を並べると、Docker が用意するもの(`/dev` など)のほかは、4つのファイルだけでした。

```text
server                         17,359,774 バイト
dist/index.html                       386
dist/assets/index-Cz0ReIzn.css      4,973
dist/assets/index-D1PjTovV.js     105,581
```

空の場所で動くのは、Go の実行ファイルが1つで完結するからです。`CGO_ENABLED=0` は、C言語のライブラリに頼らない実行ファイルを作る指定です。頼っていると、`scratch` にはそのライブラリがないので、起動できません。

| 得られるもの | 失うもの |
|---|---|
| 小さい。ビルドに使う `golang` のイメージは 845MB ある | シェルがない。中に入って調べられない |
| 攻撃者が使える道具がない | 外部の TLS の接続に要る、証明書の一覧がない |
| 脆弱性を調べる対象が、自分のコードと依存物だけになる | |

(「得られるもの」の下の2行は解釈です。)

証明書の一覧は、今は要りません。サーバーから外へ、TLS で接続することがないためです。外部のメールサーバーへ暗号化して送るようになれば、要ります(解釈)。

`USER 65532:65532` は、管理者(root)でない利用者で動かす指定です。65532 という番号に、特別な意味はありません。名前が登録されていなくても、番号だけで動きます。

## compose.yaml: 起動用と検査用

Docker Compose は、複数のコンテナの設定を1つのファイルに書き、まとめて動かす道具です。`compose.yaml` には14のサービスがありますが、`docker compose up` で動くのは3つです。

```text
$ docker compose config --services
db mail app
$ docker compose --profile check config --services
mail-test postgres-test e2e go mail api-doc client db external-refs gitleaks
go-arch-lint gofmt golangci-lint app
```

違いは `profiles` です。

[compose.yaml の gitleaks](../../../../ca-chat-app/blob/v0.1.0/compose.yaml#L98-L105)

```yaml
  # 秘密を含めないことの確認(CMN-05)
  gitleaks:
    profiles: ["check"]
    image: zricethezav/gitleaks:v8.30.1
    working_dir: /repo
    network_mode: none
    volumes:
      - .:/repo:ro
```

`profiles` を書いたサービスは、その名前を指定したときだけ対象になります。書いていないサービスは、いつも対象です([Use service profiles](https://docs.docker.com/compose/how-tos/profiles/))。

検査のサービスは、立ち上げたままにはしません。`Makefile` は `docker compose --profile check run --rm <サービス>` で、1回だけ動かして消します。

### 渡す権限を、絞る

上の `gitleaks` の指定には、2つの絞り込みがあります。

- **`:ro`** は、読み取り専用です。検査の道具が、手元のコードを書き換えることはありません。
- **`network_mode: none`** は、通信をさせません。リポジトリの全体を読む道具が、外へ何かを送ることもできません。

`gitleaks`、`gofmt`、`client`、`external-refs` が、通信なしで動きます。クライアントのテストが通信なしで通ることは、本物のサーバーに頼っていないことの確かめにもなっています(解釈)。

### 準備ができるまで、待つ

コンテナが**動き出した**ことと、接続を**受け付ける**ことは違います。PostgreSQL は、起動してから準備に少しかかります。

[compose.yaml の app の depends_on](../../../../ca-chat-app/blob/v0.1.0/compose.yaml#L39-L44)

```yaml
    depends_on:
      # PostgreSQL と、案内の受け口が、接続を受け付けるまで、待つ。待つ処理を、アプリには、書かない。
      db:
        condition: service_healthy
      mail:
        condition: service_healthy
```

[compose.yaml の db の healthcheck](../../../../ca-chat-app/blob/v0.1.0/compose.yaml#L71-L75)

```yaml
    healthcheck:
      test: ["CMD", "pg_isready", "--username=chat", "--dbname=chat"]
      interval: 2s
      timeout: 5s
      retries: 30
```

`healthcheck` は、2秒ごとに `pg_isready` を実行して、受け付けるかを確かめます。`app` は、`service_healthy` になるまで起動しません([Control startup order](https://docs.docker.com/compose/how-tos/startup-order/))。コメントのとおり、待つ処理をアプリに書かずに済みます。

`mail` には `healthcheck` が書いてありません。Mailpit のイメージが、自分で持っているためです(`docker image inspect` で確かめた。2027-01-02)。

待つのは起動のときだけです。動いている途中でデータベースが止まったときのことは、アプリの側で扱います。

### 秘密は、ファイルで渡す

[compose.yaml の secrets](../../../../ca-chat-app/blob/v0.1.0/compose.yaml#L7-L11)

```yaml
# PostgreSQL のパスワード(CMN-05)。リポジトリの作業の場所の外のファイルから、コンテナの /run/secrets/pg_password に渡す。
# 場所の指定がない場合は、理由を示して、失敗する。
secrets:
  pg_password:
    file: ${CHAT_PG_PASSWORD_FILE:?環境ファイル(.env)に、CHAT_PG_PASSWORD_FILE(PostgreSQL のパスワードのファイルの場所)を、指定してください。手順は、README「端末を用意する」にあります}
```

パスワードは、リポジトリの**外**のファイルにあります。コンテナの中では `/run/secrets/pg_password` というファイルに見えます。

```mermaid
flowchart LR
  F["PC のファイル<br>…/ca-chat-app/<br>pg-password"] -->|"secrets"| D["db<br>/run/secrets/pg_password"]
  F -->|"secrets"| A["app<br>/run/secrets/pg_password"]
  E[".env<br>ファイルの<br>場所だけ"] -.->|"場所を教える"| F
```

環境変数で渡す方が簡単ですが、環境変数は、そのコンテナのすべてのプロセスから読め、調べ物のときに記録へ出てしまうこともあります([Secrets in Compose](https://docs.docker.com/compose/how-tos/use-secrets/))。ファイルなら、`secrets` に挙げたサービスにだけ渡ります。

`${CHAT_PG_PASSWORD_FILE:?…}` の `:?` は、値がなければ、後ろの文を表示して失敗する書き方です([Interpolation](https://docs.docker.com/reference/compose-file/interpolation/))。`.env` のない場所で試すと、こうなりました。

```text
required variable CHAT_PG_PASSWORD_FILE is missing a value: 環境ファイル(.env)に、
CHAT_PG_PASSWORD_FILE(PostgreSQL のパスワードのファイルの場所)を、指定してください。…
```

既定のパスワードを用意しておけば、手順は減ります。しかし、そのまま本番へ持ち出す誤りが起こり得ます。ca-chat-app は、既定の値を持たないことを選びました。

パスワードを作るスクリプトも、値を画面に出しません。

[scripts/new-pg-password.sh の、作る所](../../../../ca-chat-app/blob/v0.1.0/scripts/new-pg-password.sh#L30-L34)

```sh
# 乱数 32 バイトを、16進の 64 文字にする。接続の指定で、特別な意味を持つ文字を、含まない。
umask 022
od -An -N32 -tx1 /dev/urandom | tr -d ' \n' > "$target"
echo >> "$target"
chmod 644 "$target"
```

乱数から作るので、覚えやすい値を人が選ぶことはありません。PostgreSQL がパスワードを読むのは、データを**初めて作るとき**だけです。後からファイルだけを替えると、接続できなくなります。

### ポートは、自分だけに開く

`app` の `ports` は、`"127.0.0.1:8080:8080"` です([引用](../01-overview/02-system-overview.md#実行時の構成))。先頭のアドレスを省いて `"8080:8080"` と書くと、同じネットワークのほかの機器からも開けるようになります。Docker の文書も、公開は初めから安全ではない、と注意しています([Port publishing](https://docs.docker.com/engine/network/port-publishing/))。

`db` には `ports` がありません。同じ Compose の中のコンテナは、公開しなくても `db:5432` のようにサービスの名前で届きます。公開するのは、PC のブラウザから開くものだけです。

この指定を見張る検査は、ありません。変更は、レビューで確かめます(ADR-0007「帰結」)。

### データを、残すか捨てるか

| サービス | 置き場所 | 消えるとき |
|---|---|---|
| `db` | ボリューム `chat-pgdata` | 自分で消したとき。`docker compose down` では残る |
| `postgres-test` | `tmpfs`(メモリの上) | コンテナを消したとき |
| `go`、`golangci-lint` | ボリューム `go-mod`、`go-build`、`golangci-cache` | 自分で消したとき |

[compose.yaml の postgres-test](../../../../ca-chat-app/blob/v0.1.0/compose.yaml#L107-L127)

```yaml
  # テストのための PostgreSQL(ADR-0004)。保管データを、メモリの上に置く。db と、同じ版、同じ設定とする。
  # 動作検証の保管データ(db)を、使わない。make server-test と make e2e が、終わった後に、止めて、消す。
  postgres-test:
    profiles: ["check"]
    image: postgres:19.0-bookworm
    command:
      - "-c"
      - "log_error_verbosity=terse"
    # …(略)
    tmpfs:
      - /var/lib/postgresql
    healthcheck:
      test: ["CMD", "pg_isready", "--username=chat", "--dbname=chat_test"]
      interval: 1s
      timeout: 5s
      retries: 60
```

`postgres-test` は、`db` と同じ版、同じ設定で、保管する場所だけを替えています。テストのたびに空から始まり、手で試しているデータとは混ざりません。

3行目のボリュームは、道具のキャッシュです。中身を消しても、次の実行が遅くなるだけです。

## なぜこうしたか

| 採らなかった案 | 理由 |
|---|---|
| Go と Node.js を PC に直接入れる | 版の管理と手順が増える |
| 画面の開発用のサーバーを置く | 起動の形が2つになる。1つなら、手で確かめた形とテストした形が同じになる |
| パスワードを Compose のファイルや `.env` に書く | リポジトリや作業の場所に、秘密が置かれる |
| パスワードなしで接続を受け付ける | ローカルに限る指定を、本番へ持ち出す誤りが起こり得る |
| PostgreSQL のポートを `127.0.0.1` に公開する | 今の機能には要らない。コンテナの中の道具で確かめられる |

出所は、ADR-0007「検討した代替案」です。

払ったものもあります。コードを変えるたびにビルドが要り、エディターの補完も働きません(同「帰結」)。

## つまずきやすい点

- **`docker compose exec app sh` は使えない。** `scratch` にシェルがないためです。`executable file not found in $PATH` と表示されます。調べるときは `docker compose logs app` を見ます。データベースは、`docker compose exec db psql -U chat chat` で開けます。
- **`docker compose down -v` は、データまで消す。** `-v` はボリュームも消す指定です。付けなければ、利用者も会話も残ります。
- **`localhost` が、場所によって違うものを指す。** コンテナの中の `localhost` は、そのコンテナ自身です。`app` から見たデータベースは `localhost` ではなく `db` です。
- **`docker compose run` は、古いイメージを作り直さない。** `Makefile` が、先に `build` を実行しているのはこのためです。
- **この構成を、そのまま本番に置かない。** 通信が暗号化されていません。本番の環境(ca-chat-app の文書では「設置環境」)の構成は、別に定めることになっています(ADR-0007「帰結」)。

## 次に読む資料

[Make と GitHub Actions](04-make-and-ci.md)
