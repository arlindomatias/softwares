# Planejamento do leitor pessoal de literatura biomédica

**Objetivo** — Abrir o aplicativo no computador ou celular, descobrir o que saiu nas revistas e nos temas acompanhados, salvar um artigo, baixá-lo (se disponível) e consultar página do artigo. A ideia é fazer um aplicativo igual ao antigo Researcher 

**Decisões do projeto** — Uso individual, interface em inglês, sem IA e sem mensalidade. Títulos, nomes de revistas e resumos ficam no idioma fornecido pela fonte. A referência de experiência é o Researcher, com foco no feed cronológico e no controle das assinaturas pelo leitor.

**Instalação por usuário** — Cada instalação atende uma única pessoa. Quem usar o projeto pelo GitHub cria a própria instalação, com contas próprias na Cloudflare e no Google e chave própria do NCBI. O repositório não contém credenciais.

**Proposta para a primeira versão** — Um aplicativo web instalável (PWA), com uma conta privada, PubMed como fonte inicial e sincronização em nuvem. Validar primeiro o percurso completo de um artigo entre os dois dispositivos. A frequência de atualização e os limites de histórico abaixo são parâmetros iniciais para teste.

## 1. Como será o uso

1. Em **Explore**, pesquisar uma revista pelo nome ou ISSN, confirmar a revista correta e tocar em **Follow journal**.
2. Em **My feeds**, escolher **Create feed**, dar um nome à busca e conferir os resultados em **Preview results** antes de salvar.
3. Em **Home**, ver artigos recentes de todas as assinaturas. Cada cartão mostra revista, data de publicação, título, autores, trecho do resumo quando disponível e por que o artigo apareceu.
4. Abrir um artigo para ler **Abstract**, consultar **View on PubMed** ou seguir **View publisher page** quando houver DOI. Usar **Open free PDF** quando houver versão aberta. Usar **Save** para guardá-lo.
5. No computador, abrir **Library** e encontrar o mesmo artigo salvo, com o estado de leitura atualizado.

| Tela | Ações e comportamento |
| --- | --- |
| Home | Alternar entre **All** e **Unread**, atualizar com **Refresh** e retomar a posição ao voltar do artigo. |
| Explore | Separar **Journals** de **Articles**. Permitir uma busca avulsa sem criar uma assinatura. |
| My feeds | Listar revistas e buscas, contagem de não lidos, última atualização e ações **Edit**, **Pause** e **Unfollow**. |
| Library | Buscar nos artigos salvos por título, autor ou revista. **Remove from library** mantém o estado de leitura. |
| Settings | Cadastrar a chave do NCBI e o email de contato, mostrar sincronização, exportar e importar dados, instalar o app e encerrar sessão. |

No celular, usar navegação inferior e uma coluna. No computador, usar barra lateral, lista e painel de leitura. Garantir navegação por teclado, foco visível, contraste adequado e botões com rótulos acessíveis. Manter também erros, datas, textos de instalação e mensagens de acessibilidade em inglês.

### Regras do feed

- Ordenar pela entrada do registro no PubMed, com desempate por PMID. Exibir **Published** e **Added to PubMed** separadamente para explicar artigos antigos que acabaram de chegar.
- Exibir cada PMID uma só vez em **Home**. Se um artigo pertencer a uma revista e a uma busca, mostrar ambas em **Matched by** e manter o artigo nos dois feeds.
- Marcar como lido ao abrir os detalhes. Rolar a lista ou salvar um cartão preserva a condição de não lido. Disponibilizar **Mark as unread**.
- Ao deixar de seguir uma revista ou apagar uma busca, preservar os salvos e os artigos das demais assinaturas. Ao editar uma busca, recalcular seus resultados sem apagar os marcadores pessoais.
- Diferenciar uma busca sem resultados (**No matches found**) de uma indisponibilidade (**Update failed. Showing previous results.**). Mostrar **No abstract available** quando faltar resumo.

## 2. Busca biomédica

Começar com dois modos. **Simple search** oferece campos para todos os termos, qualquer termo e exclusões, com escolha entre título e título/resumo. **Advanced search** aceita a consulta do PubMed diretamente. Mostrar a consulta final e avisos devolvidos pela fonte. Os exemplos abaixo servem para teste e não serão assinaturas automáticas.

| Exemplo de feed | Consulta para testar no PubMed |
| --- | --- |
| Nature Medicine | `"Nature Medicine"[jour]` |
| Gut microbiome | `"gut microbiota"[tiab] OR "gut microbiome"[tiab]` |
| Exercise and insulin sensitivity | `exercise[tiab] AND "insulin sensitivity"[tiab]` |
| Sarcopenia reviews | `sarcopenia[mh] AND systematic review[pt]` |

Usar o catálogo da NLM para distinguir revistas homônimas e guardar nome, identificador e ISSNs disponíveis. Validar a busca da revista no PubMed antes de ativá-la. Informar que o aplicativo cobre os artigos presentes nessa base. Filtros MeSH e tipo de publicação podem omitir artigos cuja indexação ainda esteja incompleta.

### Coleta e atualização

1. Consultar o PubMed com **ESearch**. Na primeira carga, buscar os últimos 30 dias pela data de criação do registro (`[crdt]`). Mostrar o período coberto e permitir ampliar o histórico sob demanda.
2. Buscar metadados com **EFetch** em pequenos lotes de PMIDs inéditos ou alterados. Preservar seções do resumo, DOI, autoria, revista, datas, tipo de publicação e avisos de retratação disponíveis. Não inventar dia ou mês quando a data for parcial.
3. Tentar atualizar cada feed a cada seis horas, mesmo com o app fechado. Buscar desde a última coleta concluída, repetindo as últimas 48 horas para cobrir atrasos. Reavaliar semanalmente registros modificados via `[lr]` para captar correções e indexação tardia.
4. Dividir intervalos acima do limite de 9.999 resultados do ESearch. Se um único dia exceder o limite, sinalizar cobertura parcial e sugerir uma consulta mais específica. Nunca apresentar uma coleta truncada como completa.
5. Compartilhar entre buscas manuais e automáticas um limite de até dez requisições por segundo com a chave NCBI do usuário. A chave é obrigatória para ativar a coleta. Validar a chave ao salvar. Identificar o cliente com `tool` e `email`. Em erros 429 ou 5xx, respeitar `Retry-After` e repetir com espera crescente.
6. Gravar progresso por lote e avançar a data da última coleta completa apenas após concluir todas as páginas. Retomar falhas sem apagar resultados anteriores nem duplicar registros.

### Texto completo gratuito

Consultar Unpaywall pelo DOI e PMC pelo PMID ao abrir o artigo. Abrir o PDF no site de origem, sem hospedar cópia. Enviar ao Unpaywall o email cadastrado em Settings. Mostrar **No free PDF found** quando não houver versão aberta.

## 3. Arquitetura proposta

| Camada | Escolha e responsabilidade |
| --- | --- |
| Interface | React, TypeScript e Vite. Manifesto de instalação e service worker para os arquivos estáticos. |
| Hospedagem e API | Cloudflare Workers com Static Assets no endereço gratuito do serviço. Cliente e API na mesma origem. |
| Acesso privado | Login com Google OAuth e lista de acesso restrita ao identificador da conta do proprietário. Sessão em cookie seguro, HttpOnly e SameSite. Validar sessão e origem nas alterações. |
| Credenciais | Chave do NCBI cifrada no D1, com a chave de cifragem em um segredo do Worker. Nunca devolver a chave ao navegador. |
| Dados | Cloudflare D1 como fonte compartilhada entre dispositivos. Índices para consultas por feed, data, PMID e estado de leitura. |
| Atualização | Cron Trigger para processar pequenos lotes pendentes. Distribuir o trabalho ao longo do período de seis horas. |
| Dispositivo | IndexedDB para cópias locais de salvos e alterações pendentes. Limpar dados privados no logout. |

### Dados e sincronização

| Registro | Conteúdo mínimo |
| --- | --- |
| `feeds` | ID, nome, tipo, consulta, identificador da revista, versão, pausa e última coleta concluída. |
| `articles` | PMID único, DOI opcional, título, revista, autores, datas, resumo quando permitido e link da fonte. |
| `feed_articles` | Par único de feed e PMID, com data de inclusão. |
| `article_state` | PMID, estado de leitura, estado de salvamento e versão independente de cada campo. |
| `sync_jobs` | Feed, versão da consulta, janela de datas, página pendente, tentativas e último erro. |

Enviar ações explícitas como `saved=true`, com identificador único para evitar repetições. Atualizar ao abrir o app, voltar à aba ou tocar em **Refresh**. Uma alteração de leitura no celular deve coexistir com um salvamento no computador. Se dois dispositivos alterarem o mesmo campo a partir de versões diferentes, mostrar o estado atual e oferecer **Apply my change**. Indicar alterações ainda locais com **Pending sync**.

Exportar JSON versionado com assinaturas, configurações, PMIDs, DOIs e estados pessoais. Importar com prévia, mesclar por identificador e testar a restauração em uma base vazia. Não exportar credenciais. Preservar atribuições e avisos de direitos autorais. Usar links para os textos completos e não hospedar PDFs.

## 4. Como manter a meta de R$ 0 por mês

Usar apenas planos gratuitos, sem domínio próprio, serviços pagos de IA ou publicação em lojas. As cotas podem mudar. Revalidar os limites oficiais antes da implantação e registrar o consumo durante o piloto.

| Recurso gratuito | Referência para dimensionar o piloto |
| --- | --- |
| Workers | 100 mil requisições por dia, 10 ms de CPU por execução e 50 subrequisições externas por execução. O limite de CPU também vale para Cron Triggers, com até 5 por conta. |
| D1 | 5 milhões de linhas lidas e 100 mil gravadas por dia, 500 MB por banco e 5 GB por conta. Cada índice alterado conta como linha gravada adicional. Limite de 100 parâmetros por consulta. |

**Primeiro teste técnico** — Simular 20 revistas e 10 buscas com quatro ciclos ao dia. São 120 consultas iniciais de descoberta, além de paginação, detalhes e uso interativo. Medir CPU por execução, linhas lidas e gravadas e crescimento do banco por sete dias. Comparar a contagem de PMIDs com a mesma consulta e janela no PubMed.

- Medição local em Node, em 24/12/2026, com 100 artigos reais. O `fast-xml-parser` gastou cerca de 178 ms de CPU. A extração direta dos campos gastou cerca de 2,5 ms. PMID, título, DOI, revista e contagens de autores e seções do resumo coincidiram nos 100 registros.
- Medição no Cloudflare gratuito, em 24/12/2026, com gravação no D1. Lotes de 25 gastaram de 5 a 14 ms, com mediana de 8 ms. Lotes de 50 gastaram de 6 a 11 ms, com mediana de 8 ms. Lotes de 100 gastaram de 16 a 19 ms. Nenhuma execução foi interrompida, mas o plano não deve contar com essa tolerância.
- Usar a extração direta, em lotes de 25. Repetir a medição com o coletor completo no piloto.
- Simulação local, em 24/12/2026, com 30 feeds, 12 mil artigos, 6 mil lidos e 300 salvos. O cron ocioso leria 9,2 milhões de linhas por dia, acima da cota de 5 milhões. Com o índice `article_state_saved`, lê 0,95 milhão. Cada carga da lista de feeds lê 29,5 mil linhas. Confirmar no piloto.
- Sem chave NCBI, 6 das 8 primeiras execuções no Cloudflare falharam com erro 429. A chave é indispensável. Confirmar no piloto que ela resolve.
- Começar com lotes pequenos. Se o processamento de XML ultrapassar o limite, usar ESummary para os cartões e obter o abstract ao abrir o artigo. Nesse modo, omitir a prévia do resumo até ele ser carregado.
- Ao atingir 80% de uma cota diária, adiar coletas em segundo plano e preservar a capacidade de leitura e sincronização. Se a automação não couber, oferecer atualização ao abrir o aplicativo e **Refresh** manual, indicando a última coleta.
- Como política inicial, remover após 90 dias metadados de artigos não salvos que estejam fora do histórico ativo. Manter identificadores e estados pessoais. Nunca apagar salvos para liberar espaço automaticamente.
- Exibir falhas de sincronização e manter alterações locais pendentes se a cota se esgotar. Não ativar cobrança automática.

## 5. Ordem de implementação e divisão entre agentes

| Etapa | Responsável sugerido | Entrega e critério de conclusão |
| --- | --- | --- |
| 0. Viabilidade | Integração científica + infraestrutura | Testar uma revista e uma busca reais, medir custos por lote, iniciar o piloto e definir o formato comum dos dados. |
| 1A. Coleta | Integração científica | Implementar catálogo, consultas, normalização, paginação e recuperação de falhas. Repetir uma coleta sem duplicar PMIDs. |
| 1B. Interface | Frontend | Construir as cinco telas em inglês com exemplos no formato acordado. Navegar do primeiro acesso ao artigo salvo em tela pequena e grande. |
| 1C. Persistência | Infraestrutura | Implementar login privado, banco, API e sincronização. Bloquear uma segunda conta e verificar a persistência após recarregar. |
| 2. Integração | Coordenação | Conectar as três entregas a dados reais. Seguir uma revista no celular, salvar no computador e conferir o resultado no celular. |
| 3. Piloto pessoal | Coordenação e testes | Validar as cotas, instalar a PWA, testar falhas e restaurar um backup. Definir a frequência sustentável com os dados do piloto. |

As etapas 1A, 1B e 1C podem ocorrer em paralelo após a etapa 0. O contrato compartilhado deve incluir artigos sem abstract, datas incompletas, múltiplas correspondências e erros de atualização.

### Critérios para começar a usar diariamente

- [ ] Instalar e abrir a PWA no celular e no computador. Testar inicialmente em Chrome no Galaxy S24+ e um navegador desktop, registrando os ambientes efetivamente validados.
- [ ] Confirmar que todos os textos produzidos pelo app estão em inglês.
- [ ] Criar, editar, pausar e remover uma assinatura de revista e uma busca booleana.
- [ ] Conferir que um artigo de dois feeds aparece uma vez em **Home** e em ambos os feeds individuais.
- [ ] Salvar no celular e abrir no computador. Marcar como não lido no computador e confirmar no celular após sincronizar.
- [ ] Desconectar a rede, consultar um artigo salvo em cache e sincronizar uma alteração ao reconectar.
- [ ] Simular falha do PubMed durante a paginação e conferir a retomada sem perda de resultados.
- [ ] Verificar que visitantes sem sessão não conseguem acessar feeds, biblioteca ou endpoints de atualização.
- [ ] Exportar e restaurar assinaturas e salvos sem duplicação.
- [ ] Encerrar o piloto sem cobrança e registrar quais limites exigiram ajustes.

## 6. Depois da primeira versão

1. **Cobertura e acesso** — Avaliar Europe PMC como fonte adicional. Adicionar RSS apenas para revistas com atrasos relevantes. Cruzar PMID e DOI normalizado antes de mesclar registros de fontes distintas.
2. **Organização** — Coleções, anotações, exportação RIS para Zotero e filtros visuais por tipo de estudo.
3. **Conveniência** — Tema escuro, notificações opcionais por feed e acompanhamento de autores. Validar permissões e suporte em cada sistema.

Reavaliar o consumo a cada integração. Manter recomendações por IA, tradução automática e resumos gerados fora do escopo.

## Referências técnicas

- [PubMed Help — campos, datas e sintaxe de busca](https://pubmed.ncbi.nlm.nih.gov/help/)
- [NLM Catalog — revistas](https://www.ncbi.nlm.nih.gov/nlmcatalog/journals)
- [NCBI — políticas de acesso às E-utilities](https://www.ncbi.nlm.nih.gov/books/NBK25497/) e [referência das operações](https://www.ncbi.nlm.nih.gov/books/NBK25499/)
- [Cloudflare Workers — limites](https://developers.cloudflare.com/workers/platform/limits/) e [Cron Triggers](https://developers.cloudflare.com/workers/configuration/cron-triggers/)
- [Cloudflare D1 — cotas gratuitas](https://developers.cloudflare.com/d1/platform/pricing/) e [limites por banco](https://developers.cloudflare.com/d1/platform/limits/)
