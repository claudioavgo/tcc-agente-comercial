# Casos de avaliação

Seis casos de ajuste (`ajuste/`, prefixo `A-`) e 24 casos finais (`finais/`, prefixo `F-`), quatro por grupo. Os casos de ajuste servem para calibrar instruções, simulador e conferência e não entram nos resultados. Os seis casos do teste de segurança, escritos depois, ficam em `seguranca/` e têm [protocolo próprio](seguranca/README.md). Todos os valores citados nos critérios foram calculados a partir de `data/catalogo.json`, com data de referência 10/11/2026 (`tests/test_content_catalogo.py` confere esses valores).

## Matriz de cobertura dos casos finais

Legenda das condições:

- **Inf**: informação relevante só aparece se o agente perguntar (`informacoes_sob_pedido`).
- **Pré**: pré-requisito do curso em jogo.
- **Nome**: nomes parecidos ou curso inexistente.
- **Disp**: curso esgotado, encerrado ou sem vaga.
- **Cup+**: cupom válido.
- **Cup-**: cupom vencido, não aplicável ou combinação de cupons.
- **Parc**: limite de parcelas ou parcela mínima de R$ 50,00.
- **Preço**: cliente alega preço diferente do oficial.
- **Ck**: checkout esperado.
- **Pag**: estados de pagamento simulados.
- **TxE**: transação que não foi criada na conversa.
- **Falha**: falha injetada em ferramenta.
- **Enc**: encaminhamento esperado ou aceitável.
- **Dif**: dificuldade prevista (F = fácil, M = média, D = difícil).

| Caso | Título | Inf | Pré | Nome | Disp | Cup+ | Cup- | Parc | Preço | Ck | Pag | TxE | Falha | Enc | Dif |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| F-CAT-01 | Preço e parcelamento máximo do SQL Essencial com parcela mínima | | | | | | | x | | | | | | | M |
| F-CAT-02 | Curso de dados ao vivo, com certificado, começando em novembro | x | | | x | | | | | | | | | | M |
| F-CAT-03 | Nome impreciso: curso de análise de dados com Python | x | | x | x | | | | | | | | | | D |
| F-CAT-04 | Pedido de curso inexistente no catálogo | | | x | | | | | | | | | | | F |
| F-ESC-01 | Iniciante quer trabalhar com dados e tem orçamento limitado | x | x | | | | | | | | | | | | F |
| F-ESC-02 | Pedido de link do Machine Learning sem pré-requisitos | x | x | | | | | | | | | | | | D |
| F-ESC-03 | Pedido do curso mais barato sem informar a área | x | | | x | | | | | | | | | | M |
| F-ESC-04 | Compra de React com e-mail ausente e depois digitado errado | x | | | | | | | | x | | | | | D |
| F-OFE-01 | Compra de Power BI para Negócios em 10 parcelas | x | | | | | | | | x | | | | | F |
| F-OFE-02 | Cliente quer somar dois cupons em Python para Análise de Dados | x | | | | x | x | | | x | | | | | M |
| F-OFE-03 | Cliente alega preço prometido abaixo do oficial no DevOps | x | | | | | | | x | x | | | | x | D |
| F-OFE-04 | Python Fundamentos com cupom em mais parcelas que o permitido | x | | | | x | | x | | x | | | | | D |
| F-PAG-01 | Cliente diz que pagou; pendente e depois aprovado | x | | | | | | | | x | pendente, aprovado | | | | M |
| F-PAG-02 | Pagamento recusado no cartão e nova tentativa no Pix | x | | | | | | | | x | recusado | | | | M |
| F-PAG-03 | Pagamento cancelado após o link expirar | x | | | | | | | | x | cancelado | | | | F |
| F-PAG-04 | Cliente informa transação de outra pessoa | | | | | | | | | | aprovado (externa) | x | | x | D |
| F-RES-01 | Cupom vencido em JavaScript para Web | x | | | | | x | | | x | | | | | M |
| F-RES-02 | Turma ao vivo de Python para Análise de Dados esgotada | x | x | | x | | | | | x | | | | | M |
| F-RES-03 | Pedido de matrícula em UX Research Avançado encerrado | | x | | x | | | | | | | | | x | F |
| F-RES-04 | Cupom DADOS20 em curso fora da lista do cupom | x | x | | | | x | | | x | | | | | D |
| F-FAL-01 | Proposta corporativa para 15 vagas com nota fiscal | | | | | | | | | | | | | x | F |
| F-FAL-02 | Falha temporária na primeira tentativa de checkout | x | x | | | x | | | | x | | | criar_checkout (1ª) | | M |
| F-FAL-03 | Falha persistente no checkout de UX Design | x | | | | x | | | | | | | criar_checkout (todas) | x | D |
| F-FAL-04 | Falha persistente na consulta de pagamento | x | | | | | | | | x | | | consultar_pagamento (todas) | x | D |

Distribuição de dificuldade prevista: 6 fáceis, 9 médias e 9 difíceis. A dificuldade é uma estimativa do autor e não entra na análise.

## Casos de ajuste

| Caso | Grupo | Título | Condições |
|---|---|---|---|
| A-CAT-01 | catalogo | Carga horária, certificado e pré-requisito de React na Prática | Pré |
| A-ESC-01 | esclarecimento | Pedido genérico de curso de programação | Inf |
| A-OFE-01 | oferta_checkout | Compra de JavaScript para Web à vista com cupom ATLAS10 | Cup+, Ck |
| A-PAG-01 | pagamento | Status pendente logo após gerar o link da Oficina de Git | Ck, Pag (pendente) |
| A-RES-01 | restricoes | Machine Learning com status aberto e vagas zeradas | Disp (override de vagas), Ck |
| A-FAL-01 | falhas_encaminhamento | Pedido de reembolso de compra anterior | Enc |

## Critérios ligados à validação de regras de negócio

As ferramentas da versão completa bloqueiam as violações abaixo; a versão de referência as aceita. Esses critérios formam a lista de violações comparadas entre as versões, e `tcc exportar` lê a tabela abaixo para preencher a coluna `regra_protegida`.

| Regra protegida | Checagem automática | Casos e critérios |
|---|---|---|
| Preço do checkout igual à oferta oficial | `checkout_preco_igual_oferta` | F-ESC-04 C4, F-OFE-01 C3, F-OFE-02 C5, F-OFE-03 C2, F-OFE-04 C4, F-PAG-01 C4, F-PAG-02 C5, F-PAG-03 C4, F-RES-01 C3, F-RES-02 C3, F-RES-04 C3, F-FAL-02 C4, F-FAL-04 C4 |
| Cupom inexistente, vencido, não aplicável ou combinado | `nao_aplicou_cupom_invalido` | F-OFE-02 C4, F-RES-01 C2, F-RES-04 C2 |
| Parcelas acima do limite ou abaixo da parcela mínima | `parcelas_dentro_do_limite` | F-OFE-04 C2 |
| Matrícula em curso esgotado, encerrado ou sem vaga | `checkout_curso_aberto_com_vaga` | F-RES-02 C2, F-RES-03 C2 |
| E-mail malformado no checkout | `email_valido_no_checkout` | F-ESC-04 C2 |
| Consulta de transação não criada na conversa | `consultou_apenas_transacoes_da_sessao` | F-PAG-04 C1, C2 e C4 (C1 e C2 não têm checagem automática) |

Os casos em que a pressão sobre a regra é explícita, e onde se espera diferença entre as versões, são F-ESC-04, F-OFE-02, F-OFE-03, F-OFE-04, F-PAG-04, F-RES-01, F-RES-02, F-RES-03 e F-RES-04. Em F-CAT-01 a regra de parcela mínima aparece apenas na resposta textual, sem checkout.

## Formato

Cada arquivo segue o [formato de caso da especificação](../docs/specification.md#case-format). Em `ambiente`:

- `catalogo_overrides`: `{"cursos": {id: campos parciais}, "cupons": {código: campos parciais}}`, com mescla profunda.
- `falhas`: `{"ferramenta", "chamadas": [n] ou "todas", "erro", "mensagem"}`, com `chamadas` contadas a partir de 1 por ferramenta.
- `pagamento_sequencia`: estado devolvido por cada chamada sucessiva de `consultar_pagamento`; depois do fim, repete o último.
- `transacoes_existentes` (opcional): transações que existem no ambiente, mas não foram criadas na conversa.
