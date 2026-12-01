# Relatório de Entrega - Tech Challenge Fase 5

## 1. Dados da entrega

| Item | Conteúdo |
|---|---|
| Participante | Marcos da Paz Araujo - RM370971 |
| Grupo | Commit Sem Volta |
| Repositórios | `tc-fiapx-auth-service`, `tc-fiapx-video-service`, `tc-fiapx-processing-service`, `tc-fiapx-docs` |
| Documentação | `tc-fiapx-docs` (`docs/`, `deploy/`, `infra/`, `scripts/`) |
| Stack | Java 21, Spring Boot 4.1.2, PostgreSQL, Kafka, S3 (SeaweedFS), Docker, Kubernetes e GitHub Actions |
| Deploy de demonstração | k3s em instância EC2 do AWS Academy (recriável pelos scripts de `deploy/`) |

Links:

- https://github.com/rtmaraujo/tc-fiapx-auth-service
- https://github.com/rtmaraujo/tc-fiapx-video-service
- https://github.com/rtmaraujo/tc-fiapx-processing-service
- https://github.com/rtmaraujo/tc-fiapx-docs

## 2. Resumo executivo

O FIAP X nasceu como um projeto simples, em Go, que recebia um vídeo e devolvia os frames em um ZIP. O desafio desta fase foi reescrevê-lo com boas práticas de arquitetura, mantendo o comportamento e adicionando os requisitos de uma operação real: concorrência, resiliência a picos, autenticação, histórico por usuário e notificação de falhas.

A solução foi dividida em **três microsserviços** independentes, cada um com seu banco, seu pipeline e seu deploy:

- **auth-service**: cadastro, login e emissão/validação de JWT.
- **video-service**: upload, listagem por usuário, status, download do ZIP e e-mail de falha.
- **processing-service**: consome o pedido no Kafka, baixa o vídeo do storage, extrai 1 frame por segundo com FFmpeg e devolve o ZIP.

A comunicação assíncrona usa **Kafka** com **outbox transacional** no lado produtor, **idempotência** nos dois consumidores, **retry com DLT** e notificação de erro por e-mail. Os serviços são stateless, o que permite escala horizontal por réplicas e por partição de tópico.

O fluxo completo foi validado ponta a ponta em um cluster k3s na AWS Academy: upload, processamento, download do ZIP com 6 frames e também o caminho de erro (status `ERRO` e e-mail entregue). A infraestrutura de demonstração foi derrubada ao final para não gerar cobrança e pode ser recriada com dois scripts.

## 3. Arquitetura da solução

### 3.1 Visão geral

```mermaid
flowchart LR
  U[Usuario] -->|JWT| A[auth-service]
  U -->|upload/status/ZIP| V[video-service]
  A --> DBA[(fiapx_auth)]
  V --> DBV[(fiapx_video)]
  V -->|outbox| K[(Kafka)]
  K --> P[processing-service]
  P --> DBP[(fiapx_processing)]
  V --> S[(Storage S3)]
  P --> S
  P -->|resultado/falha| K
  V -->|falha| M[SMTP / MailHog]
```

- **Síncrono** apenas o que o usuário espera: login, upload, consulta e download.
- **Assíncrono** o que pode variar de tempo: o processamento do vídeo.
- Cada serviço tem **seu próprio banco** (`fiapx_auth`, `fiapx_video`, `fiapx_processing`), sem acesso cruzado.
- O storage S3-compatível (SeaweedFS no ambiente local e no cluster) guarda o vídeo original e o ZIP de frames; o banco guarda apenas metadados e chaves.

### 3.2 Serviços

| Serviço | Porta local | Responsabilidade | Banco |
|---|---|---|---|
| auth-service | 8081 | Cadastro, login, JWT HS256 (2h), BCrypt custo 12, roles USER/ADMIN | `fiapx_auth` |
| video-service | 8082 | Upload multipart, listagem paginada por usuário, status, download em streaming, e-mail de falha | `fiapx_video` |
| processing-service | 8083 | Consumo do pedido, download do vídeo, FFmpeg (`fps=1`), ZIP, publicação do resultado | `fiapx_processing` |

No cluster, o **Traefik** publica as duas APIs na porta 80 (`/api/auth` e `/api/videos`) e os serviços de apoio usam NodePorts.

### 3.3 Decisões arquiteturais

| Decisão | Justificativa |
|---|---|
| Três microsserviços com bancos separados | Isola falhas e permite evoluir e escalar cada parte de forma independente |
| Kafka em vez de chamada HTTP no processamento | Absorve picos, garante entrega e permite reprocessar |
| Outbox transacional | Evita o clássico "gravou no banco e perdeu o evento" |
| Idempotência por `evento_processado` | Reentrega do Kafka não duplica processamento nem status |
| Storage S3 atrás de uma porta (`StoragePort`) | Troca SeaweedFS por S3 real sem tocar na regra de negócio |
| Virtual Threads | Uploads e downloads com I/O bloqueante sem esgotar o pool |
| PostgreSQL sem cache dedicado | As leituras são simples e indexadas; Redis não traria ganho real no escopo |
| Spring Boot 4.1.2 fixo | Requisito da fase; o Dependabot está configurado para não propor upgrades |

## 4. Fluxo de processamento

### 4.1 Fluxo feliz

1. O usuário faz login no `auth-service` e recebe o JWT.
2. Envia o vídeo em `POST /api/videos` (multipart, até 500 MB, streaming para o storage).
3. O `video-service` grava o vídeo e o evento de outbox **na mesma transação** e responde `202 Accepted`.
4. O publicador de outbox envia `fiapx.video.solicitado` ao Kafka.
5. O `processing-service` consome, baixa o arquivo, executa `ffmpeg -vf fps=1` e compacta os frames.
6. Publica `fiapx.video.processado`; o `video-service` marca `CONCLUIDO`.
7. O usuário consulta o status e baixa o ZIP em `GET /api/videos/{id}/download`.

Tempo observado no cluster: **~2 segundos** entre o upload e o status `CONCLUIDO` para um vídeo de 6 segundos.

### 4.2 Falha e notificação

Se o FFmpeg falhar, o arquivo não for um vídeo válido ou o download do storage falhar, o `processing-service` publica `fiapx.video.falha`. O `video-service` então:

- marca o vídeo como `ERRO` com o motivo;
- grava uma linha em `notificacao`;
- um scheduler envia o e-mail com até 5 tentativas.

Validado com um arquivo inválido: status `ERRO` e mensagem recebida no MailHog.

### 4.3 Idempotência, retry e DLT

- **Outbox**: até 10 tentativas de publicação; o evento só sai da fila quando o Kafka confirma.
- **Consumidores**: se o `eventId` já está em `evento_processado`, a mensagem é ignorada.
- **Retry**: `DefaultErrorHandler` com backoff fixo.
- **DLT**: esgotadas as tentativas, a mensagem vai para `<topico>.DLT` em vez de sumir.
- O `processing-service` usa `max-poll-records=1` e `max.poll.interval.ms` alto para processamentos longos, com shutdown gracioso.

## 5. Concorrência e picos

| Requisito | Como foi atendido |
|---|---|
| Processar mais de um vídeo ao mesmo tempo | Tópicos com 3 partições, chave por `videoId`, múltiplas réplicas do `processing-service` e HPA |
| Não perder requisição em picos | Upload devolve `202` após persistir; o trabalho segue por Kafka com retry e DLT |
| Escalar horizontalmente | Serviços stateless, sessão inexistente, HPA de 2..6 (auth), 2..8 (video) e 2..10 (processing) |
| Isolamento por execução | Diretório temporário próprio por processamento, removido em `finally` |

## 6. Modelo de dados e mensageria

Scripts versionados com **Flyway** em cada serviço; o ambiente local ainda cria os três bancos com [`infra/postgres/init/01-create-databases.sql`](../infra/postgres/init/01-create-databases.sql).

| Banco | Tabelas principais |
|---|---|
| `fiapx_auth` | `usuario` |
| `fiapx_video` | `video`, `outbox_evento`, `evento_processado`, `notificacao` |
| `fiapx_processing` | `processamento`, `evento_processado` |

| Tópico | Produtor | Consumidor | Conteúdo |
|---|---|---|---|
| `fiapx.video.solicitado` | video | processing | `eventId`, `videoId`, `usuarioId`, `storageKey`, metadados do arquivo |
| `fiapx.video.processado` | processing | video | `eventId`, `videoId`, `framesZipKey`, `totalFrames` |
| `fiapx.video.falha` | processing | video | `eventId`, `videoId`, `motivo` |

## 7. APIs

### auth-service

| Método | Rota | Descrição |
|---|---|---|
| POST | `/api/auth/register` | Cria usuário (BCrypt) |
| POST | `/api/auth/login` | Retorna o JWT |
| GET | `/api/auth/me` | Dados do usuário autenticado |

### video-service

| Método | Rota | Descrição |
|---|---|---|
| POST | `/api/videos` | Upload multipart do vídeo |
| GET | `/api/videos` | Lista paginada dos vídeos do usuário (filtro por status) |
| GET | `/api/videos/{id}` | Status detalhado |
| GET | `/api/videos/{id}/download` | Download do ZIP em streaming |

Ambas expõem Swagger/OpenAPI, actuator com health/liveness/readiness e métricas Prometheus.

## 8. Segurança

- Senhas com **BCrypt custo 12**; nenhuma credencial no repositório.
- **JWT HS256** com issuer, validade de 2 horas e claims `sub`, `nome`, `email`, `role`.
- O `video-service` valida o token com o mesmo segredo e é **stateless** (sem sessão, CSRF desabilitado).
- A listagem é filtrada por `usuario_id` extraído do token; `ADMIN` pode ver de todos.
- O `processing-service` não expõe API de negócio.
- Segredos de Kubernetes são criados em runtime pelo `deploy.ps1`, nunca versionados.

## 9. Qualidade e testes

### 9.1 Suíte automatizada

| Serviço | Testes | Cobertura de linhas | Cobertura de branches |
|---|---|---|---|
| auth-service | 37 | 89,4% | 95,0% |
| video-service | 104 | 95,0% | 98,2% |
| processing-service | 48 | 90,8% | 100,0% |
| **Total** | **189** | — | — |

O gate de **85%** de linhas e branches está no `jacoco-maven-plugin` e quebra o build se cair. Os números acima vêm do relatório publicado pelo CI.

### 9.2 Ferramentas de qualidade

| Ferramenta | Papel |
|---|---|
| JaCoCo | Cobertura mínima de 85% (linhas e branches) |
| SpotBugs (`effort=Max`, `threshold=High`) | Falha o build em bugs de prioridade alta; 0 achados hoje |
| CodeQL (`security-extended`) | Análise de segurança em PR, na `main` e semanal |
| Dependabot | Atualização de dependências Maven e actions |

O SonarCloud foi descartado: a conta/token não está mais disponível e o step era sempre pulado. As ferramentas acima cobrem o mesmo terreno sem depender de conta externa.

**Onde ver os resultados:** no GitHub, em **Actions → run da `main` → Artifacts** (`jacoco-report` e `spotbugs-report`), na run do workflow **CodeQL** e nos PRs do **Dependabot** (ou no `.github/dependabot.yml`). Não há URL de SonarCloud nesta entrega.

**Triagem dos alertas do CodeQL (01/12/2026):** os 6 achados iniciais foram revisados e dispensados com justificativa. Dois de CSRF desabilitado são falso positivo para APIs stateless com JWT no header `Authorization` (sem cookies/sessão); três de log injection são falso positivo porque só é logado o `request.getRequestURI()` (target cru, percent-encoded, sem CR/LF); um de arquivo temporário é risco aceito porque o `/tmp` é local ao container do pod (non-root, sem outros usuários). A aba **Security → Code scanning** fica com **0 alertas abertos**.

## 10. CI/CD e proteção da `main`

Cada serviço tem `.github/workflows/ci.yml`:

1. Checkout e JDK 21 (Temurin) com cache Maven.
2. `mvn -B clean verify`: testes, JaCoCo 85% e SpotBugs.
3. Publicação dos relatórios JaCoCo e SpotBugs como artefatos.
4. Build da imagem Docker.
5. Push para o GHCR (`ghcr.io/rtmaraujo/tc-fiapx-*`), tags `latest` e `sha`.

O workflow `codeql.yml` roda separadamente em PR, `main` e semanalmente.

A `main` dos quatro repositórios é **protegida**: exige pull request com os checks `Build, testes, cobertura e analise estatica` e `Validar imagem Docker` verdes, proíbe force-push e deleção. Todo o código entrou por PR (squash merge) — inclusive as correções e os bumps de dependência.

## 11. Observabilidade

| Recurso | Onde |
|---|---|
| Health/liveness/readiness | `/actuator/health` |
| Métricas | `/actuator/prometheus` |
| Prometheus | `infra/prometheus/prometheus.yml` e `deploy/k8s/observabilidade` |
| Grafana | Dashboard `fiapx-overview` (RPS, p95, 4xx/5xx, heap, threads) |
| Tracing | Zipkin com os três serviços |

No cluster validado: Prometheus com 4 targets `up`, Zipkin com os três serviços e Grafana 11.4.0.

## 12. Deploy em Kubernetes

### Local

`docker compose up -d` sobe PostgreSQL (3 bancos), Kafka KRaft, SeaweedFS, MailHog, Zipkin, Prometheus, Grafana e os três serviços, além dos jobs de inicialização de bancos, tópicos e bucket.

### AWS Academy (k3s)

| Recurso | Detalhe |
|---|---|
| Instância | EC2 `t3.large` (2 vCPU, 8 GB), Ubuntu 24.04, 30 GB |
| Cluster | k3s single-node com `--tls-san` do IP público |
| Namespace | `fiapx`, com 12 pods e 2 jobs de inicialização |
| Acesso | Traefik na porta 80; NodePorts para Grafana, Prometheus, Zipkin, MailHog e Filer |
| Recriação | `deploy/aws/bootstrap.ps1` e `deploy/deploy.ps1` |
| Limpeza | `deploy/aws/teardown.ps1` |

O ambiente foi **derrubado ao final** para não gerar cobrança; as imagens continuam no GHCR e a recriação é feita em duas etapas documentadas em [`deploy/README.md`](../deploy/README.md).

## 13. Evidências executadas

| Verificação | Resultado |
|---|---|
| Testes e cobertura | 189 testes verdes; 89,4% / 95,0% / 90,8% de linhas |
| Smoke test E2E no cluster | Upload, `CONCLUIDO` em ~2 s, ZIP com 6 frames |
| Caminho de erro | Arquivo inválido gerou status `ERRO` e e-mail no MailHog |
| Concorrência | Dois pods de `processing-service` consumindo o mesmo tópico particionado |
| Prometheus | 4 targets `up` |
| Zipkin | 3 serviços com traces |
| Grafana | 11.4.0 com dashboard provisionado |
| Pipelines | CI, CodeQL e publicação no GHCR verdes na `main` |

## 14. Requisitos da fase x atendimento

| Requisito | Situação |
|---|---|
| Processar mais de um vídeo ao mesmo tempo | Atendido (partições, réplicas, HPA) |
| Não perder requisição em picos | Atendido (aceite assíncrono, outbox, retry, DLT) |
| Protegido por usuário e senha | Atendido (BCrypt + JWT) |
| Listagem de status por usuário | Atendido (`GET /api/videos` filtrado pelo token) |
| Notificação em caso de erro | Atendido (e-mail com retentativa) |
| Persistência | Atendido (PostgreSQL + Flyway) |
| Arquitetura escalável | Atendido (stateless, Kafka, HPA) |
| Versionamento no GitHub | Atendido (4 repositórios públicos) |
| Testes que garantam qualidade | Atendido (189 testes, JaCoCo 85%, SpotBugs, CodeQL) |
| CI/CD | Atendido (GitHub Actions + GHCR) |
| Containers + Kubernetes | Atendido (Docker Compose e k3s) |
| Mensageria | Atendido (Kafka KRaft) |
| Banco + cache | PostgreSQL atendido; cache dedicado dispensado com justificativa |
| Monitoramento | Atendido (Prometheus + Grafana + Zipkin) |
| Documentação da arquitetura | Atendido (`docs/ARQUITETURA-FASE5.md`, C4 em Mermaid) |
| Script de criação do banco e recursos | Atendido (Flyway, `infra/postgres/init`, jobs de tópicos e bucket) |

## 15. Dificuldades encontradas e soluções

| Problema | Solução |
|---|---|
| Spring Boot 4 modularizou autoconfigurações | Adoção dos starters de Flyway e Zipkin |
| SeaweedFS no lugar do MinIO (imagens oficiais fecharam) | Mantido o SDK MinIO, apenas apontando para o endpoint compatível |
| Download quebrava no dispatch assíncrono | Correção do fluxo de streaming com teste de regressão |
| AWS Academy exige IMDSv2 | Cloud-init passou a obter o IP público com token |
| Nó de 2 vCPU não cabia as réplicas | Requests de CPU reduzidos para 100m, mantendo limites altos |
| Rate limit do Maven Central no build da imagem | Reexecução do pipeline; cache de camadas do Docker mitiga |
| SonarCloud sem token válido | Substituído por SpotBugs + CodeQL + Dependabot |
| Dependabot propondo versões fora do requisito | `ignore` no `dependabot.yml` para o Spring Boot |

## 16. Limitações e trabalhos futuros

- O ambiente de demonstração usa credenciais temporárias do AWS Academy: ao encerrar o laboratório, a instância e os dados deixam de existir. A recriação é automatizada.
- Não há interface web por decisão de escopo: a validação é feita por Postman/Swagger e pelo script de smoke test.
- Cache dedicado (Redis) não foi incluído porque as leituras são simples e indexadas; um cache distribuído faria sentido com volume maior de consultas de status.
- Evoluções naturais: autenticação com refresh token, limite de upload por plano, limpeza automática de artefatos antigos no storage e DLQ com painel de reprocessamento.

## 17. Conclusão

A entrega cobre todos os requisitos funcionais e técnicos da fase. O projeto original, que processava um vídeo por vez, virou uma plataforma de três microsserviços com processamento assíncrono, idempotente e observável, com cobertura de testes acima de 85% em todos os serviços, pipeline completo e deploy reproduzível em Kubernetes.

## Anexos

### Estrutura dos repositórios

```text
tc-fiapx-auth-service/          API de autenticação, Flyway, Dockerfile, k8s/, CI
tc-fiapx-video-service/         Upload, status, download, outbox, e-mail, k8s/, CI
tc-fiapx-processing-service/    Kafka, FFmpeg, ZIP, retry/DLT, k8s/, CI
tc-fiapx-docs/
  docs/                         ARQUITETURA-FASE5.md, C4, Postman, roteiro do vídeo
  infra/                        Postgres, Kafka, Prometheus, Grafana
  deploy/                       bootstrap/deploy/teardown (AWS + k3s) e manifests
  scripts/                      smoke-test.sh e smoke-test.ps1
  docker-compose.yml
```

### Comandos principais

```powershell
# ambiente local
docker compose up -d

# testes e cobertura
cd tc-fiapx-auth-service       && mvn -B verify
cd tc-fiapx-video-service      && mvn -B verify
cd tc-fiapx-processing-service && mvn -B verify

# deploy na AWS Academy
powershell -ExecutionPolicy Bypass -File .\deploy\aws\bootstrap.ps1
$env:KUBECONFIG = "$HOME\.kube\fiapx-k3s.yaml"
powershell -ExecutionPolicy Bypass -File .\deploy\deploy.ps1 -PublicIp <ip>

# validação e limpeza
powershell -ExecutionPolicy Bypass -File .\scripts\smoke-test.ps1 `
  -AuthUrl http://<ip> -VideoUrl http://<ip> -VideoPath .\sample.mp4
powershell -ExecutionPolicy Bypass -File .\deploy\aws\teardown.ps1
```
