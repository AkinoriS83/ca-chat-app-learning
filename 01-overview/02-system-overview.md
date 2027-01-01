# システムの全体像

## この資料で分かること

- 動いているときに、どのプログラムがどうつながっているか
- データがどこに置かれ、何で消えるか
- リポジトリのどこに何があるか
- 使っている技術の一覧と、それを説明する資料

先に読む資料: [ca-chat-app とは](01-what-is-ca-chat-app.md)

## 実行時の構成

`docker compose up` で、コンテナが3つ動きます。

```mermaid
flowchart LR
  subgraph PC["開発者の PC"]
    BA["ブラウザ<br>アプリの画面"]
    BM["ブラウザ<br>メールを読む画面"]
    subgraph DC["Docker Compose"]
      APP["app<br>サーバー(Go)"]
      DB[("db<br>PostgreSQL")]
      MAIL["mail<br>Mailpit"]
    end
  end
  BA -->|"HTTP、WebSocket<br>localhost:8080"| APP
  APP -->|"SQL<br>5432"| DB
  APP -->|"SMTP<br>1025"| MAIL
  BM -->|"HTTP<br>127.0.0.1:8025"| MAIL
```

| コンテナ | 役割 | PC に公開するポート |
|---|---|---|
| `app` | サーバー。画面のファイルの配布、API、即時の配信を1つのプロセスで行う | 8080 |
| `db` | 保管先 | なし |
| `mail` | メールの受け口。受け取ったメールを外へ送らずに溜め、画面で見せる | 8025(画面だけ) |

公開するポートは、PC 自身からしか開けません。Compose のファイルで `127.0.0.1` を指定しているためです。通信経路の暗号化がまだないので、ほかの機器から届かないようにしています([ADR-0007](../../../../ca-chat-app/blob/v0.1.0/docs/adr/0007-local-development-environment.md)「決定」)。

[compose.yaml の app のポート](../../../../ca-chat-app/blob/v0.1.0/compose.yaml#L45-L48)

```yaml
    ports:
      # 開発者の端末の、自分自身を指すアドレスにだけ、公開する。この指定を、変えない。
      # アドレスを省くと、端末の、すべてのネットワークに公開される(SEC-2、ADR-0007)。
      - "127.0.0.1:8080:8080"
```

コメントの SEC-2 は、通信経路の暗号化を求める企画書の項目です。

### サーバーは1つのプログラム

サーバーのイメージには、実行ファイルと、ビルド済みの画面のファイルしか入っていません。

[Dockerfile の実行用の段](../../../../ca-chat-app/blob/v0.1.0/Dockerfile#L24-L30)

```dockerfile
FROM scratch AS runtime
COPY --from=server-build /out/server /server
COPY --from=client-build /app/dist /dist
# 管理者でない利用者で動かす。
USER 65532:65532
EXPOSE 8080
ENTRYPOINT ["/server"]
```

Nginx や Node.js は動いていません。Go のプログラムが、次の3種類の要求をすべて `localhost:8080` で受けます。

| 要求 | 使い道 |
|---|---|
| `/api/` で始まる HTTP の要求 | 登録、ログイン、送信、履歴の取得など |
| `/api/stream` への WebSocket の接続 | 届いたメッセージを、サーバーから画面へ送る |
| そのほかの HTTP の要求 | HTML、JavaScript、CSS の配布 |

画面と API の出所(オリジン)が同じなので、ほかのサイトからの利用を許可する設定(CORS)が要りません。

## データの置き場所

| 置き場所 | 置くもの | いつ消えるか |
|---|---|---|
| PostgreSQL | 利用者、登録などの申し込み、ログイン状態、会話、メッセージ | コンテナを作り直しても残る。申し込みとログイン状態は、期限が過ぎると消す |
| サーバーのメモリ | 配信の宛先(接続中の端末)、操作の頻度と失敗の回数 | サーバーを再起動すると消える |
| ブラウザの Cookie | ログイン状態を示す資格 | 最長で30日 |
| ブラウザの `localStorage` | 選んだ表示言語 | 期限はない |
| Mailpit | 送られたメール | コンテナを消すと消える |

パスワードと、ログイン状態を示す資格は、そのままの値では保管しません。保管するのは、計算した値だけです([取得する個人データの一覧](../../../../ca-chat-app/blob/v0.1.0/docs/personal-data.md))。

## リポジトリの配置

| 置き場所 | 置くもの |
|---|---|
| [server/](../../../../ca-chat-app/tree/v0.1.0/server) | サーバー。Go のモジュール。層ごとのパッケージは `internal/` の下 |
| [client/](../../../../ca-chat-app/tree/v0.1.0/client) | ブラウザで動く画面。Svelte と TypeScript |
| [e2e/](../../../../ca-chat-app/tree/v0.1.0/e2e) | ブラウザを操作して、全体を通すテスト(E2E テスト) |
| [tools/apidoc/](../../../../ca-chat-app/tree/v0.1.0/tools/apidoc) | サーバーのコードから API のドキュメントを作る道具。`server/` とは別のモジュール |
| [scripts/](../../../../ca-chat-app/tree/v0.1.0/scripts) | 配布物の検査と、パスワードのファイルを作るスクリプト |
| [docs/](../../../../ca-chat-app/tree/v0.1.0/docs) | 企画書、ユースケース記述、仕様、ADR など |
| [.claude/](../../../../ca-chat-app/tree/v0.1.0/.claude)、[CLAUDE.md](../../../../ca-chat-app/blob/v0.1.0/CLAUDE.md) | AI への指示 |
| [.github/](../../../../ca-chat-app/tree/v0.1.0/.github) | プルリクエストでの検査と、開発の工程をつなぐ仕組み |
| [compose.yaml](../../../../ca-chat-app/blob/v0.1.0/compose.yaml)、[Dockerfile](../../../../ca-chat-app/blob/v0.1.0/Dockerfile)、[Makefile](../../../../ca-chat-app/blob/v0.1.0/Makefile) | 起動と、検査とテストの手順 |

ADR(Architecture Decision Record)は、設計の判断を1件ずつ残す文書です。何を選び、何を退けたかが分かります。この資料でも、理由の出所として繰り返し引きます。一覧は [docs/adr/index.md](../../../../ca-chat-app/blob/v0.1.0/docs/adr/index.md) にあります。

## サーバーとクライアントの内側

サーバーには Clean Architecture の層があり、クライアントにはありません。

- **サーバー**: 7つの層に分け、`import` の向きを検査で強制します。[Clean Architecture の考え方](../02-clean-architecture/01-concepts.md)から説明します。
- **クライアント**: 表示、状態と手順、通信、起動の4つに分けます。`import` の向きは検査しますが、層は重ねません。規則を担うのはサーバーで、クライアントには守る対象がないためです([ADR-0002](../../../../ca-chat-app/blob/v0.1.0/docs/adr/0002-client-implementation.md)「検討した代替案」)。[クライアントの分け方](../05-client/02-client-structure.md)で説明します。

## 技術の一覧

版は `v0.1.0` の `go.mod`、`package.json`、`compose.yaml`、`Dockerfile` などから取りました。

### サーバー

| 技術 | 版 | 使い道 | 資料 |
|---|---|---|---|
| Go | 1.27(ビルドは 1.27.5) | サーバーの言語 | [このコードを読むための Go](../03-server/01-go-language.md) |
| `net/http` | 標準ライブラリ | HTTP の受け付け、経路の振り分け | [HTTP の API](../03-server/02-http-api.md) |
| `encoding/json/v2` | 標準ライブラリ | JSON の読み書き | [HTTP の API](../03-server/02-http-api.md) |
| `github.com/coder/websocket` | v1.8.17 | 即時の配信 | [WebSocket による配信](../03-server/03-websocket.md) |
| PostgreSQL | 19.0 | 保管先 | [PostgreSQL と pgx](../03-server/04-postgresql-and-pgx.md) |
| `database/sql`、`github.com/jackc/pgx/v5` | 標準ライブラリ、v5.14.1 | PostgreSQL への接続 | [PostgreSQL と pgx](../03-server/04-postgresql-and-pgx.md) |
| トランザクションとロック | — | 同時に届く要求の扱い | [トランザクションとロック](../03-server/05-transactions-and-locking.md) |
| `net/smtp`、`mime` | 標準ライブラリ | メールの送信 | [メールとログ](../03-server/06-mail-and-logging.md) |
| Mailpit | v1.35.1 | ローカルのメールの受け口 | [メールとログ](../03-server/06-mail-and-logging.md) |
| `log/slog` | 標準ライブラリ | 記録(ログ) | [メールとログ](../03-server/06-mail-and-logging.md) |

### セキュリティ

| 技術 | 版 | 使い道 | 資料 |
|---|---|---|---|
| Argon2id(`golang.org/x/crypto/argon2`) | v0.62.0 | パスワードの保管と照合 | [パスワードの保管](../04-security/01-password-storage.md) |
| Cookie、`crypto/rand`、`crypto/sha256` | 標準ライブラリ | ログイン状態 | [ログイン状態と Cookie](../04-security/02-session-and-cookie.md) |
| `Host`、`Sec-Fetch-Site`、`Origin` の確認 | — | 別のサイトからの要求を拒む | [別のサイトからの要求への防御](../04-security/03-cross-origin-defense.md) |
| メールのリンクに載せる一時的な資格 | — | 登録、再設定、メールアドレスの変更 | [メールのリンクと一時的な資格](../04-security/04-tokens-and-links.md) |
| 頻度の上限、失敗の計数 | — | 総当たりと濫用を抑える | [頻度の上限と、情報の漏れ](../04-security/05-rate-limit-and-information-leak.md) |
| Svelte の `{…}`、ESLint の禁止の規則 | — | 入力を、画面の中でプログラムとして動かさない | [頻度の上限と、情報の漏れ](../04-security/05-rate-limit-and-information-leak.md) |

### クライアント

| 技術 | 版 | 使い道 | 資料 |
|---|---|---|---|
| Svelte | 5.63.0 | 画面の部品 | [Svelte、TypeScript、Vite](../05-client/01-svelte-typescript-vite.md) |
| TypeScript | 6.0.3 | クライアントの言語 | [Svelte、TypeScript、Vite](../05-client/01-svelte-typescript-vite.md) |
| Vite | 8.4.6 | ビルド | [Svelte、TypeScript、Vite](../05-client/01-svelte-typescript-vite.md) |
| `fetch`、`WebSocket` | ブラウザの標準の機能 | サーバーとの通信 | [状態と、即時の反映](../05-client/03-state-and-realtime.md) |
| `localStorage` | ブラウザの標準の機能 | 表示言語を保つ | [多言語対応](../05-client/04-i18n.md) |

### 検査、テスト、環境

| 技術 | 版 | 使い道 | 資料 |
|---|---|---|---|
| go-arch-lint | v1.19.3 | 層の間の `import` の検査 | [構造を検査で守る](../02-clean-architecture/11-enforcing-structure.md) |
| gofmt | Go に付属 | サーバーの書式の検査 | [静的な検査](../06-quality-and-tools/02-static-analysis.md) |
| golangci-lint(depguard を含む) | v2.16.0 | サーバーの静的な検査 | [静的な検査](../06-quality-and-tools/02-static-analysis.md) |
| `go test`、`net/http/httptest` | 標準の仕組み | サーバーのテスト | [テストの道具](../06-quality-and-tools/01-test-tools.md) |
| Vitest | 5.1.2 | クライアントのテスト | [テストの道具](../06-quality-and-tools/01-test-tools.md) |
| Playwright | 1.66.1 | 全体を通すテスト(E2E テスト) | [テストの道具](../06-quality-and-tools/01-test-tools.md) |
| svelte-check | 4.8.2 | クライアントの型の検査 | [静的な検査](../06-quality-and-tools/02-static-analysis.md) |
| ESLint | 10.17.0 | クライアントの静的な検査 | [静的な検査](../06-quality-and-tools/02-static-analysis.md) |
| gitleaks | v8.30.1 | 秘密がリポジトリに入っていないかの検査 | [静的な検査](../06-quality-and-tools/02-static-analysis.md) |
| シェルスクリプト(`scripts/check-external-refs.sh`) | — | 配布物が外部を参照していないかの検査 | [静的な検査](../06-quality-and-tools/02-static-analysis.md) |
| ロックファイル(`npm ci`、`go.sum`) | — | 依存物の版と中身を固定する | [静的な検査](../06-quality-and-tools/02-static-analysis.md) |
| Docker、Docker Compose | 指定なし | 起動、ビルド、検査をすべてコンテナで行う | [Docker と Compose](../06-quality-and-tools/03-docker-and-compose.md) |
| Node.js | 26.15.1 | クライアントのビルドと検査 | [Docker と Compose](../06-quality-and-tools/03-docker-and-compose.md) |
| GNU Make | 指定なし | 検査とテストの手順をまとめる | [Make と GitHub Actions](../06-quality-and-tools/04-make-and-ci.md) |
| GitHub Actions | — | プルリクエストでの検査 | [Make と GitHub Actions](../06-quality-and-tools/04-make-and-ci.md) |
| `go/ast`、`go/types` | 標準ライブラリ | API のドキュメントを作る道具 | [API のドキュメントを作る道具](../06-quality-and-tools/05-api-doc-generator.md) |

### 開発の進め方

| 技術 | 使い道 | 資料 |
|---|---|---|
| 企画書から詳細設計までの文書 | 決めたことと理由を残す | [文書と、機能の切り分け](../07-development-process/01-documents-and-slices.md) |
| Claude Code(CLAUDE.md、rules、skills) | AI と開発を進める | [AI との開発](../07-development-process/02-working-with-ai.md) |

## なぜこうしたか

| 採らなかった案 | 理由 | 出所 |
|---|---|---|
| Web フレームワーク、ORM、依存の注入を自動で行う道具を使う | 依存物は、軽量で用途を絞ったものにする。フレームワークの型は、ハンドラーの外へ漏れやすい | [ADR-0001](../../../../ca-chat-app/blob/v0.1.0/docs/adr/0001-server-implementation-and-layers.md) |
| API も配信も、すべて WebSocket で行う | 要求と応答の対応や時間切れを、自分で定めることになる | [ADR-0003](../../../../ca-chat-app/blob/v0.1.0/docs/adr/0003-client-server-communication.md) |
| 画面の開発用のサーバーを、別に動かす | 起動の形が2つになる。1つなら、手で確かめた形とテストした形が同じになる | [ADR-0007](../../../../ca-chat-app/blob/v0.1.0/docs/adr/0007-local-development-environment.md) |
| Go と Node.js を PC に直接入れる | 版の管理と手順が増える | 同上 |

配信の宛先をメモリに置けるのは、サーバーが1台だからです。台数を増やすには、宛先をサーバーの間で共有する仕組みが要ります。ca-chat-app は、その仕組みを今は作りません。代わりに、替えるときに影響が広がらない場所(出力ポートの後ろ)に置いています([ADR-0005](../../../../ca-chat-app/blob/v0.1.0/docs/adr/0005-delivery-destination-registry.md))。

## つまずきやすい点

- **アプリは `localhost`、メールは `127.0.0.1` で開く。** アプリが受け付ける名前は `localhost` だけです。一方、メールの画面を `localhost` で開くと、アプリの Cookie がその画面にも送られます。Cookie はポートを区別しないためです([RFC 6265「8.5. Weak Confidentiality」](https://www.rfc-editor.org/rfc/rfc6265#section-8.5)。2027-01-01 に確認)。手順は [README](../../../../ca-chat-app/blob/v0.1.0/README.md)「起動する」にもあります。
- **コードを変えても、自動では反映されない。** `docker compose up -d --build` でビルドし直します。
- **サーバーを再起動しても、ログインは切れない。** ログイン状態は PostgreSQL にあります。切れるのは WebSocket の接続です。つなぎ直すには、アプリを開き直します。
- **「app」が3つある。** Compose のサービス `app`、サーバーの組み立てのパッケージ `internal/app`、クライアントの `state/app.ts` は、別のものです。

## 次に読む資料

[Clean Architecture の考え方](../02-clean-architecture/01-concepts.md)
