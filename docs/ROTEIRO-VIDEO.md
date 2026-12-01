# Roteiro do video - FIAP X Fase 5

Duracao alvo: **9 a 10 minutos** (limite do edital: 10). Gravacao de tela com narracao.

## Antes de gravar (checklist)

- [ ] Cluster AWS no ar: `bootstrap.ps1` + `deploy.ps1` concluidos (todos os pods `Running`, 2 jobs `Completed`)
- [ ] Smoke test executado com sucesso nos ultimos 10 minutos
- [ ] `sample.mp4` (8 s, gerado pelo `deploy/README.md`) e `video-invalido.mp4` na pasta de trabalho
- [ ] Environment `FIAPX-Fase5.aws` selecionado no Postman, com `host` = IP do cluster
- [ ] Abas abertas: os 4 repositorios no GitHub, `docs/RELATORIO-FASE5.pdf`, `docs/ARQUITETURA-FASE5.md`, Postman, MailHog, Grafana, Prometheus, Zipkin e Filer
- [ ] Terminal com fonte grande e **sem** variaveis `AWS_*`, tokens ou senhas visiveis
- [ ] Microfone testado, notificacoes silenciadas, gravacao em 1080p
- [ ] Cronometro/roteiro a vista (o corte tem que ficar abaixo de 10:00)

### Endpoints do cluster (troque `<ip>`)

> `<ip>` é o IP público impresso pelo `bootstrap.ps1` na sessão da gravação (muda a cada
> recriação do cluster). No Postman, atualize o **Current Value** de `host` para
> `http://<ip>` antes de rodar a coleção.

| Servico | URL |
|---|---|
| API auth | `http://<ip>/api/auth` |
| API video | `http://<ip>/api/videos` |
| Grafana | `http://<ip>:30300` (`admin` / `fiapx12345`) |
| Prometheus | `http://<ip>:30090` |
| Zipkin | `http://<ip>:30941` |
| MailHog | `http://<ip>:30825` |
| SeaweedFS Filer | `http://<ip>:30888` |

> Swagger/OpenAPI nao passa pelo Traefik (as rotas sao so `/api/auth` e `/api/videos`).
> Para mostrar no video, rode em outro terminal:
> `kubectl -n fiapx port-forward svc/tc-fiapx-auth-service 18081:8081` e abra
> `http://localhost:18081/swagger-ui.html`. No Plano B local, use `localhost:8081`.

## 0:00 - 0:45 | Abertura e entrega

> "Este e o FIAP X da Fase 5. O projeto recebe videos, processa os frames de forma
> assincrona e devolve um ZIP. A versao original era em Go; nesta fase eu reimplementei
> em Java 21 com Spring Boot 4.1.2, em tres microsservicos."

Mostrar rapidamente:

1. Seu nome/RM e o grupo: **Marcos da Paz Araujo - RM370971 - Commit Sem Volta**.
2. Os quatro repositorios no GitHub (tres servicos + docs).
3. O PDF da entrega (`docs/RELATORIO-FASE5.pdf`) e a pasta `docs/`.

## 0:45 - 2:15 | Arquitetura

Abrir `docs/ARQUITETURA-FASE5.md` e o diagrama C4 de conteineres
(`docs/c4/02-conteineres.mmd`) e destacar:

1. Tres servicos independentes: auth (8081), video (8082) e processing (8083).
2. Kafka com tres topicos: `fiapx.video.solicitado`, `processado` e `falha`.
3. **Outbox transacional**: video e evento gravados na mesma transacao, sem perder pedido em picos.
4. **Idempotencia** pela tabela `evento_processado`; **retry + DLT** nos consumidores.
5. PostgreSQL com um banco por servico e migracoes Flyway.
6. Storage S3-compativel (SeaweedFS) para o video original e o ZIP.
7. Notificacao de falha por e-mail com retentativa (MailHog no laboratorio).
8. Prometheus, Grafana e Zipkin para metricas, dashboards e tracing.
9. Escala: 3 particoes por topico, replicas e HPA (2..10 no processing).

## 2:15 - 3:10 | Autenticacao

No Postman:

1. `Registrar usuario` -> mostrar **201** e o corpo.
2. `Login` -> mostrar o `accessToken` e explicar que a colecao salva o token.
3. `Usuario autenticado` -> mostrar **200** e o `role`.

Falar: "A senha usa BCrypt custo 12. O token e HS256, issuer fiapx-auth, validade de 2
horas. O video-service valida o mesmo segredo e nao chama o auth a cada requisicao."

## 3:10 - 4:40 | Upload e processamento

1. Executar `Upload de video` com `sample.mp4`.
2. Mostrar **202 Accepted**, o header `Location` e `status = PENDENTE`.
3. Abrir o Filer (`http://<ip>:30888`) e mostrar o objeto em
   `videos/{usuarioId}/{videoId}/original.mp4`.
4. Mostrar os logs do processing:

```powershell
kubectl -n fiapx logs -l app=tc-fiapx-processing-service --tail=30 -f
```

5. Explicar: "O upload e streaming (ate 500 MB) direto para o S3. O `OutboxPublisher`
   publica em ate 2 s. O processing baixa o video, roda `ffmpeg -vf fps=1`, compacta os
   frames e publica o resultado."

## 4:40 - 5:40 | Status, listagem e download

1. `Consultar status` ate `CONCLUIDO` (no cluster leva ~2 s para um video de 8 s).
2. `Listar videos` -> mostrar paginacao e filtro por status.
3. `Baixar ZIP dos frames` -> abrir o ZIP e mostrar `frame_00001.jpg`, `frame_00002.jpg`, ...
4. Explicar o isolamento: outro usuario recebe **404** para o mesmo id.
5. Comentar o download em streaming (`Content-Disposition` e `Content-Length`).

## 5:40 - 6:40 | Falha e notificacao por e-mail

1. Fazer upload de `video-invalido.mp4` (um README/PDF renomeado).
2. Mostrar o status virando `ERRO`.
3. Abrir o MailHog (`http://<ip>:30825`) e mostrar o e-mail com motivo e identificador.
4. Mostrar `GET /api/videos?status=ERRO`.

Falar: "A notificacao fica persistida e o scheduler reenvia com ate 5 tentativas; uma
indisponibilidade momentanea do SMTP nao perde o aviso."

## 6:40 - 7:40 | Observabilidade

1. Grafana -> dashboard "FIAP X - Visao geral": RPS, latencia p95, 4xx/5xx, heap, threads.
2. Zipkin (`http://<ip>:30941`) -> um trace do upload atravessando os servicos.
3. Prometheus (`http://<ip>:30090`) -> `Status > Targets` com os 4 targets `UP` e uma query
   simples, por exemplo `http_server_requests_seconds_count{application="tc-fiapx-video-service"}`.

## 7:40 - 8:40 | Testes, qualidade e CI/CD

Mostre o resultado ja rodado (nao rode ao vivo: leva minutos):

```powershell
cd tc-fiapx-auth-service       ; mvn -B verify
cd ..\tc-fiapx-video-service   ; mvn -B verify
cd ..\tc-fiapx-processing-service ; mvn -B verify
```

Mostrar o resumo: **37 + 104 + 48 = 189 testes**, cobertura de linhas **89,4% / 95,0% /
90,8%** (branches 95,0% / 98,2% / 100%), gate de **85%** no JaCoCo e **SpotBugs** sem achados.

Mostrar no GitHub:

- `.github/workflows/ci.yml`: build, testes, cobertura, SpotBugs, imagem Docker e push no GHCR.
- `.github/workflows/codeql.yml`: analise de seguranca.
- Um PR mergeado: branch -> PR -> checks verdes -> squash merge (a `main` e protegida).

**SonarCloud:** nao existe URL de SonarCloud nesta entrega. A conta/token nao esta mais
disponivel e o step era sempre pulado; a substituicao esta documentada no relatorio
(secao 9.2). Mostre as URLs reais:

- CI e artefatos: `https://github.com/rtmaraujo/tc-fiapx-auth-service/actions`
  (run da `main` -> **Artifacts**: `jacoco-report` e `spotbugs-report`).
- CodeQL: `.github/workflows/codeql.yml` e a run verde em **Actions**.
- Dependabot: mostre um PR do Dependabot ou o `.github/dependabot.yml`
  (a pagina de alertas esta desabilitada; as atualizacoes versionadas estao configuradas).

**CodeQL — alertas:** a aba **Security -> Code scanning** esta com **0 alertas abertos**.
Os 6 achados iniciais foram triados e dispensados com justificativa (visivel em
**Dismissed**):

- 2 x CSRF desabilitado (auth e video) -> falso positivo: API stateless com JWT no header
  `Authorization`, sem cookies de sessao; clientes nao-browser.
- 3 x log injection (auth e video) -> falso positivo: loga apenas `request.getRequestURI()`
  (target cru, percent-encoded); o Tomcat rejeita CR/LF na request-line.
- 1 x arquivo temporario (processing) -> risco aceito: `/tmp` e local ao container do pod,
  non-root, sem outros usuarios, e o diretorio e removido no `finally`.

> Fala sugerida: "O SonarCloud nao esta mais disponivel; substitui por SpotBugs no build,
> CodeQL e Dependabot no GitHub, com gate de 85% no JaCoCo. Sem depender de licenca externa."

## 8:40 - 9:30 | Kubernetes, deploy e encerramento

Mostrar rapidamente:

```powershell
kubectl -n fiapx get pods -o wide
kubectl -n fiapx get hpa
kubectl -n fiapx get jobs
```

- `k8s/deployment.yaml` com probes, resources e securityContext.
- `k8s/hpa.yaml` com 2..10 replicas no processing.
- `k8s/ingressroute.yaml` com `/api/auth` e `/api/videos`.

Fechar retomando os requisitos: processa varios videos em paralelo, nao perde pedidos em
picos, autenticacao usuario/senha, listagem por usuario, e-mail de erro, persistencia,
escalabilidade, testes, CI/CD, Docker/Kubernetes, Kafka, PostgreSQL + storage S3,
Prometheus/Grafana e documentacao C4.

> "O projeto original em Go foi preservado em `legacy/projeto-fiapx`. A versao Java esta
> em quatro repositorios: tres servicos e o repositorio de documentacao e infraestrutura.
> O relatorio completo e os dados da entrega estao em `docs/`."

## Depois de gravar

1. Publicar no YouTube como **nao listado** e copiar o link.
2. Atualizar a linha do video em `docs/marcos_araujo_rm370971.txt`.
3. Rodar `py docs/build-pdf.py` e conferir `docs/marcos_araujo_rm370971.pdf`.
4. Abrir PR no repo docs, aguardar e mergear (a `main` e protegida).
5. Rodar `deploy/aws/teardown.ps1` e conferir que nao sobrou instancia/volume/SG/key pair.

## Plano B (ambiente local)

| Problema | Alternativa |
|---|---|
| Cluster AWS fora ou sem credencial | `docker compose up --build -d` e usar `localhost` (8081/8082/3000/8025/9411/8888) |
| Docker sem recursos | Aumentar memoria do Docker Desktop ou gravar so auth + video + infra |
| FFmpeg lento | Usar `sample.mp4` de 8 a 10 s |
| SMTP indisponivel | Mostrar a linha em `notificacao` e o log do scheduler |
| Kafka sem topicos | `docker compose up kafka-init` e aguardar |
| Upload grande | Demonstrar com `sample.mp4`; o limite de 500 MB fica na explicacao |

## Checklist final do video

- [ ] Duracao abaixo de 10:00
- [ ] Audio limpo e tela legivel (1080p)
- [ ] Mostrou documentacao, arquitetura e o fluxo funcionando
- [ ] Mostrou nome/RM e os quatro repositorios
- [ ] Nenhum segredo, token ou credencial apareceu
- [ ] Link publicado e gravado no `marcos_araujo_rm370971.txt` + PDF regenerado
