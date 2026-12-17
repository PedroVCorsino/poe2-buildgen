# Gerador de builds PoE2 — design

> **Status:** proposta v4, nada implementado. A v2 adicionou horizonte (endgame / campanha / completo), política de respec e iteração contínua (§5 e §6). A v3 adicionou portabilidade: qualquer pessoa com o repo ou o zip pede a qualquer IA com execução de código (§7). A v4 adiciona descoberta e recomendação para quem ainda não sabe o que quer (§4, S1a).
> **Base:** os builds do projeto (Cinder Anvil, Ve se joga até o fim Pedro, Para de dar respec Pedro, Sorrowstead, Instinto Mnemônico, Shadow Assassin Impale), os chats em que o pipeline foi feito à mão (`gen.py`, `validate.py`, `plan.py`, `reqs.py`, `assemble.py`, `finalize.py`) e o PoB-PoE2 no commit `01b8050` (16/12/2026).
> **Legenda:** **F** = fato conferido (dados/código/doc) · **H** = hipótese, precisa verificar · **O** = opinião/decisão de design.

---

## 0. Recomendação

1. **Pipeline determinístico em Python com uma representação intermediária central (`BuildIR`).** O `.build` (as duas variantes) e o `guia.md` são *renderizações* do mesmo IR, então não divergem. Tabelas, números e rota do guia são gerados por código; o LLM escreve só a prosa.
2. **O LLM entra só nas etapas de julgamento:** interpretar o objetivo, escolher o pacote de skills, propor regras pra mods que o classificador não reconhece, escrever a narrativa e revisar. Pathing, pontuação, sequência por nível e validação são código.
3. **Otimizador da árvore:** busca gulosa por *ganho marginal ÷ custo do caminho* + busca local, com função objetivo não linear (`α·ln Dano + (1−α)·ln Sobrevivência`, com pisos). "Tanque", "DPS", "crítico" etc. são pesos/pisos diferentes no mesmo otimizador, não código diferente.
4. **Avaliador em duas camadas:** v1 com modelo heurístico próprio (rápido, roda dentro da busca); v2 com **PoB headless** como oráculo pros top‑N candidatos. O `HeadlessWrapper.lua` existe no fork PoE2 (**F**); se roda no sandbox sem patch é **H**.
5. **Empacotamento portável:** CLI Python só com stdlib e dados embarcados. `AGENTS.md` é a entrada pra qualquer IA; `SKILL.md` (padrão aberto Agent Skills) é um atalho pra quem suporta skills. Dois papéis (revisor e pesquisador de mecânica) rodam como subagente onde a IA tiver, e como pacote auto-contido onde não tiver (§7, §9).
6. **Horizonte e respec são parâmetros do spec, não modos de código separados.** Os dois são o mesmo otimizador rodando sobre "eras": sem respec = 1 era; com respec = N eras ligadas pelo custo de devolver nós (§5).
7. **Iteração é estrutural desde o primeiro commit, não um modo que entra depois.** Cada build é um workspace versionado. Feedback vira entrada estruturada, só as etapas afetadas rodam de novo, e por padrão a nova versão muda o mínimo, respeitando o que já foi aceito (§6).
8. **O gerador nunca chama um LLM.** É uma ferramenta determinística; a IA é quem dirige. Todo julgamento da IA vira um arquivo que o CLI valida. Isso torna o gerador independente de fornecedor e reproduzível (§7).
9. **Recomendação casa fantasia + sensação de jogo, não palavra-chave com tag.** "Gosto de magia" não é a tag `Spell`. A IA traduz o pedido vago num perfil de preferências; o código pontua todos os conceitos (classe + ascendancy + skill principal) gerados a partir dos dados e devolve os mais próximos, com o motivo e o que cada um sacrifica (§4, S1a). **Nada é recomendado sem antes perguntar e confirmar:** as perguntas são adaptativas (só o que é incerto e muda o ranking), e o perfil entendido passa por uma trava de confirmação.

**Eu não faria** um subagente por etapa ("agente da árvore", "agente de gemas"). A árvore é problema de grafo: BFS + heurística resolve em milissegundos e é reproduzível; LLM fazendo pathing é pior, mais caro e não determinístico. Cada subagente começa sem contexto e relê tudo. E nem toda IA tem subagente.

---

## 1. Requisitos herdados (o que os chats anteriores ensinaram)

| Lição | Tipo | Como o gerador trata |
|---|---|---|
| Passivo usa `stringId` da árvore; skill/suporte usa `gameId` (nem sempre igual à chave do `Gems.lua`, ex.: `Metadata/Items/Gem/...` sem "s") | F | Ingest guarda só `gameId`; validador rejeita qualquer outro |
| `level_interval [X,100]` esconde o nó até o nível X → a árvore some no planner | F (testado no jogo) | Sempre duas saídas: **Completo** (`[1,100]`, nível no texto) e **Por Nível** |
| Planner faz cache por nome | F (testado) | Nome interno e nome do arquivo versionados (`vN`) automaticamente |
| Sem colchetes no nome do arquivo | F, mas é restrição da **entrega de arquivo aqui**, não do jogo (o exportador do PoB usa ` [1.0]` no nome) | Regra do emissor, não do formato |
| Família de suporte não repete **dentro** da skill; entre skills pode | F (corrigido pelo Pedro) | Usa `gemFamily` dos dados do PoB |
| ≤5 suportes por skill; ≤10 skills de gema ao mesmo tempo | ≤5: F · ≤10: observado nos guias, **H** quanto à fonte | Constraints no checker de gemas |
| v4 passou em toda validação e falhou no import | F | Validador não basta: perfil de compatibilidade a partir de arquivos que importaram + gerador de variantes de bisseção |
| PoB não modela tudo (ex.: aftershock) | F | Valor entra como **I**, com peso conservador e configurável |
| Decisão que depende de teste vira checkpoint com prazo (ex.: Infernal Cry até o lvl ~45) | O (funcionou) | Sequenciador gera checkpoints automaticamente (§4, S5) |
| Revisão pós-ato não pode mexer no que já foi alocado (sem respec) | F (regra do Pedro) | Com política `none`, a revisão trava o prefixo já alocado (§6) |
| Árvore 1.0 não tem nó de chance de crítico | F (varredura no chat do Assassin) | Arquétipo "crítico" tem checagem de viabilidade: se a fonte primária não está na árvore nem na ascendancy/skill, avisa que o build depende de item (fora do escopo, ver S6) |

**Spec oficial do `.build` (F, pathofexile.com/developer/docs/game):** formato "Version 1 (Experimental)"; `name` obrigatório; `author`, `link`, `description`, `ascendancy`, `passives`, `skills`, `inventory_slots` opcionais; `weapon_set` de 0 a 2; `inventory_slots` aceita `level_interval` e `unique_name`; **meta gems não são suportadas**. A doc não define limites de tamanho nem regras de validação — por isso o perfil de compatibilidade empírico continua necessário.

**Exportador do PoB (F, `src/Modules/BuildExportPoE2.lua`):** gera `.build` a partir de um build do PoB, mas sem `level_interval` por nó e sem ordem de alocação. Serve de **referência de schema** e de verificação cruzada, não substitui nosso emissor.

---

## 2. Visão geral

```
                        LLM                                   código
pedido ──▶ [S1 Brief] ──▶ BuildSpec.yaml ──▶ [S2 Skills] ──▶ SkillPlan ──┐
                                                  ▲                      │
PoB (commit fixo) ──▶ [S0 Ingest] ──▶ DataPack ───┼──▶ [S3 Mods→Stats] ──▶ StatTable
                                                  │                      │
                                                  │                      ▼
                                                  │             [S4 Otimizador] ──▶ TreePlan (frente de Pareto)
                                                  │                      │
                                                  │          [S5 Sequência + atributos + checkpoints]
                                                  │                      │
                                                  └──────── [S6 Ascendancy + gear] ──▶ BuildIR.json
                                                                         │
                              ┌──────────────┬───────────────────────────┼──────────────────┐
                              ▼              ▼                           ▼                  ▼
                        [S7 Validar]  [S8 .build ×2]             [S8 código PoB]     [S9 guia.md]
                                                                                            │
                                                                              [S10 Revisor — subagente]
   (iteração) feedback / pedido / nível atual ──▶ [S11 Iteração (§6)] ──▶ reroda só as etapas invalidadas
```

| # | Etapa | Executor | Entrada → saída |
|---|---|---|---|
| S0 | Ingest | código | repo PoB → `DataPack` (árvore, gemas, suportes, bases, tabelas) |
| S1a | Descoberta (opcional) | LLM interpreta, código ranqueia | preferências vagas → conceitos recomendados → conceito escolhido |
| S1 | Brief | LLM + Pedro | pedido em texto (ou conceito escolhido) → `BuildSpec.yaml` |
| S2 | Pacote de skills | LLM escolhe, código valida e ranqueia | Spec + DataPack → `SkillPlan` |
| S3 | Mods → stats | código; LLM só pra regra nova | textos dos nós → `StatTable` |
| S4 | Otimizador | código | Spec + SkillPlan + StatTable → `TreePlan` |
| S5 | Sequência | código | TreePlan → ordem por nível, atributos, checkpoints |
| S6 | Ascendancy e gear | código enumera, LLM escreve notas | → `BuildIR.json` |
| S7 | Validação | código | IR + saídas → relatório |
| S8 | Emissão | código | IR → `.build` Completo / Por Nível + código PoB |
| S9 | Guia | template (código) + prosa (LLM) | IR → `guia.md` |
| S10 | Revisão | subagente | IR + guia + spec → lista de problemas |
| S11 | Iteração | código + LLM | versão anterior + feedback → nova versão + diff (§6) |

---

## 3. Contratos

### `BuildSpec.yaml` (saída do S1)

```yaml
name: Cinder Anvil
inherits: profile/local.json        # perfil do usuário; o spec sobrescreve
class: Warrior
ascendancy: Warrior3            # ou null = o gerador escolhe
objective:
  archetype: equilibrado        # tanque | equilibrado | dano_hit | dps | critico
  alpha: null                   # override do peso de dano (0..1)
  floors:                       # pisos rígidos
    ehp_relative: 0.8           # ≥ 80% do EHP do perfil "tanque" no mesmo nível
    mana_sustain: true
weapons:
  set1: { type: mace_2h }
  set2: { type: mace_1h, offhand: shield }
defense: { armour_type: armour }   # armour | evasion | es | hybrid
horizon:
  mode: completo                # endgame | campanha | completo (§5)
  from_level: 1                 # >1 = personagem existente (character.yaml)
  to_level: 95
respec:
  policy: none                  # none | pontos | livre (§5)
  points: []                    # ex.: [{at: fim_campanha}, {at_level: 41}] ou {auto: 2}
  max_nodes_per_respec: 30
constraints:
  banned_mechanics: [trap, mine, totem]
  banned_keystones: []
  require_keystones: []
controller: xbox                # gera mapeamento de botões
theme: "ferreiro de Kitava, fogo + stun"   # usado só na prosa
trial_levels: [25, 40, 55, 68]  # T
pob_commit: 01b8050
```

### `BuildIR.json` (fonte única das saídas)

```jsonc
{
  "meta": { "name": "Cinder Anvil", "version": 3, "parent_version": 2, "pob_commit": "01b8050",
            "spec_hash": "…", "applied_feedback": ["fb-007"], "stage_hashes": { "S4": "…" } },
  "eras": [ { "id": 1, "levels": [1, 95], "label": "Única (sem respec)" } ],   // com respec: N eras + "respec": {refund: [...], gold_est: …}
  "tree": {
    "nodes": [ { "id": "armour35", "order": 7, "level": 8, "phase": "Ato 1",
                 "attr_choice": null, "note": "Sturdy Metal: …", "label": "F", "weapon_set": 0 } ],
    "checkpoints": [ { "deadline_level": 45, "depends_on": ["endurance_charges16_"],
                       "question": "Usa Infernal Cry a cada 8s no boss?", "fallback": "rota alternativa X" } ]
  },
  "ascendancy": [ { "id": "AscendancyWarrior3Notable6_7", "trial": 1, "level": 25 } ],
  "skills": [ { "id": "Metadata/Items/Gems/SkillGemBoneshatter", "button": "A", "set": 1,
                "levels": [1,100], "role": "heavy_stun",
                "supports": [ { "id": "…", "levels": [1,9], "why": "…" } ] } ],
  "gear": [ { "inventory_id": "Weapon1", "note": "…", "levels": [1,100] } ],
  "metrics": { "by_phase": [ { "phase": "Ato 3", "dmg_proxy": 0, "ehp_proxy": 0, "mana": {} } ] },
  "assumptions": [ { "id": "u_heavy_stun_boss", "value": 0.5, "label": "I", "used_by": ["mace6_"] } ]
}
```

O IR guarda **por que** cada coisa está lá (`why`, `label`, `assumptions`). É isso que permite o revisor checar o guia e o modo revisão saber o que pode mudar.

---

## 4. Etapas em detalhe

### S0 — Ingest

- Clona o PoB-PoE2 com `--depth 1 --filter=blob:none` no commit fixado e lê **só como texto**: `src/TreeData/1_0/tree.lua`, `src/Data/Gems.lua`, `src/Data/Skills/*.lua`, bases de itens, `Misc.lua` (`buildFileInventorySlotMap`).
- Parser de tabela Lua próprio (já existiu e funcionou). Alternativa: `slpp` (parser Python de tabela Lua sem execução) — **H**: desempenho num arquivo do tamanho do `tree.lua`.
- Saída: `data/snapshot/<commit>/{tree,gems,supports,bases,slots}.json`, **versionada no repo** pra funcionar offline (§7). O ingest só roda pra atualizar o snapshot (precisa de git e internet).
- Campos que importam (**F**): gema → `gameId`, `tags`, `reqStr/Dex/Int`, `Tier`, `naturalMaxLevel`; suporte → `requireSkillTypes`, `excludeSkillTypes`, `addSkillTypes`, `gemFamily`; árvore → `stringId`, arestas, `stats`, tipo (normal/notable/keystone/atributo/ascendancy), nó inicial por classe.

### S1a — Descoberta e recomendação (quando o usuário ainda não sabe o que quer)

**O problema.** "Gosto de magia" descreve uma fantasia (efeito elemental, dano à distância, visual "mágico"), não a tag `Spell`. Se a pessoa também diz "quero me sentir rápido", um Monk com cajado elemental, cujos ataques parecem magia e têm mobilidade, pode servir melhor que uma classe de caster puro. O gerador tem que casar **o que a pessoa descreve** com **o que cada conceito entrega**.

**Unidade recomendada = conceito de build:** classe + ascendancy + skill principal (+ secundária). Ex.: `Monk / Invoker + quarterstaff elemental` (o Invoker é ascendancy do Monk nos dados do 1.0, **F**; o "parece magia e é rápido" é **I**).

**Dois eixos de descrição:**

| Eixo | Dimensões | De onde vem o valor |
|---|---|---|
| Fantasia / estética | elemento (fogo, frio, raio, caos, físico), "parece magia", sombra, minion, arma específica, tema | tags das gemas e tipo de dano (**F**) + anotações curadas (**I**) |
| Sensação de jogo | velocidade e mobilidade, distância (melee / médio / longe), tanque vs vidro, burst vs contínuo, complexidade, clear vs boss | proxies calculados dos dados (**I**) + anotações curadas + feedback de jogo (**F** quando confirmado) |

**Proxies calculados (código, rótulo I):**
- **Velocidade:** tempo base de uso da skill principal; skills de movimento disponíveis pra classe/arma; densidade de nós de velocidade (ataque, cast, movimento) perto do início da classe; notáveis de ascendancy ligados a movimento ou velocidade.
- **Distância:** tags `Melee`, `Projectile`, `Area` e alcance.
- **Tanque:** defesa natural da região da classe (armour, evasão, ES) e vida/regen na ascendancy.
- **Complexidade:** quantas skills o pacote mínimo exige e se depende de combo ("aplicar X pra consumir com Y").
- **Clear vs boss:** área e encadeamento contra dano em alvo único.

**Catálogo (`knowledge/archetypes.json`):**
- **Gerado por código** a partir do snapshot: cada classe × ascendancy × skills compatíveis com as armas da classe, com as features acima. Classes e ascendancies vêm dos dados, então patch novo entra sozinho.
- **Anotações curadas** por conceito (sensação, dificuldade, sinergias conhecidas), cada uma com F/I/T e fonte. Feedback de jogo ("não me senti rápido") atualiza a anotação; confirmado em jogo vira F.
- **Semente:** os conceitos que já temos (Cinder Anvil, ME2 Vanguard, Instinto Mnemônico, Sorrowstead…), com o que você confirmou jogando.

**Fluxo:**
1. **Leitura inicial:** a IA traduz o texto livre em `preferences.json`:
   - peso por dimensão (−2 a +2);
   - restrições duras ("sem trap", "quero arco");
   - **status** de cada dimensão: `stated` (a pessoa disse), `inferred` (a IA deduziu) ou `unknown`.

   Referências também contam ("joguei de Vanguard no Mass Effect e curti") e entram como `inferred`.
2. **Rodadas de perguntas, antes de recomendar:**
   - **O que perguntar:** `buildgen elicit` mede, pra cada dimensão `inferred` ou `unknown`, o quanto ela **mexe no ranking** (varia o peso dela no intervalo possível e vê quanto o top 5 muda). Só vira pergunta o que é incerto **e** decisivo.
   - **Banco de perguntas** (`knowledge/questions.json`, em inglês; a IA traduz na hora): cada pergunta fala de experiência de jogo, não de jargão. Ex.: "Com 30 monstros na tela, você prefere: a) limpar tudo de longe, b) entrar no meio e girar, c) tanto faz". Cada resposta tem um mapeamento fixo pra pesos, então vira número de forma determinística, sem a IA reinterpretar.
   - **Formato:** 2–4 perguntas por rodada, de múltipla escolha. A IA usa o componente de pergunta da plataforma, se houver; senão, lista numerada. Sempre com "tanto faz" e espaço pra resposta livre.
   - **Quando parar:** quando o top 3 fica estável com a incerteza que resta, quando o usuário diz "pode recomendar", ou no limite de rodadas (padrão 3). Se parou pelo limite, a recomendação diz o que ficou em aberto.
3. **Confirmação do perfil (trava):** antes do `recommend`, a IA mostra o perfil em 3–5 linhas, separando o que a pessoa disse do que foi deduzido. Ex.: "você disse: magia, rapidez · eu deduzi: à distância, complexidade média · ficou em aberto: tanque vs vidro". O `recommend` se recusa a rodar enquanto `preferences.json` não tiver `confirmed: true`.
4. **`buildgen recommend`:** pontua todos os conceitos por similaridade ponderada, com as restrições como filtro. Devolve o top 5 com:
   - por que combina (as 2–3 dimensões que mais pesaram);
   - o que sacrifica;
   - confiança (quanto do score vem de proxy **I** e quanto de anotação **F**).
5. **Pergunta que mais separa:** se os 3 primeiros estão próximos, o CLI aponta a dimensão em que eles mais diferem e gera **uma** pergunta ("prefere ficar longe ou no meio dos monstros?"), não um questionário.
6. **Prévia opcional (`--preview`):** roda o otimizador em modo rápido nos 2 melhores e mostra a frente dano × sobrevivência de cada.
7. **Escolha (segunda trava):** o usuário confirma o conceito; só então ele vira o esqueleto do `spec.json` (S1), que tem sua própria confirmação antes do otimizador. Os outros conceitos ficam registrados no workspace; se o usuário se arrepender, trocar de conceito é uma iteração (§6), não um recomeço.

**Perguntar demais também é falha:** questionário longo cansa e a pessoa começa a responder "tanto faz". Por isso o critério "só o que mexe no ranking" e o limite de rodadas. Quem já sabe o que quer pula a S1a inteira.

**Limites:** sensação é subjetiva e os proxies são aproximados. A recomendação ordena candidatos plausíveis e explica a troca; quem decide é o usuário. No começo, a qualidade depende das anotações curadas; com uso, o feedback de jogo calibra o catálogo.

### S1 — Brief (LLM + Pedro)

- O LLM transforma o pedido em `BuildSpec.yaml` e pergunta **só** o que muda o resultado: arma por set, tipo de defesa, mecânicas proibidas, arquétipo, SSF/trade.
- Pedidos vagos ("quero algo tanque com fogo") viram spec com campos marcados `inferred: true`, mostrados pro Pedro confirmar antes do S4.
- O S1 sempre define `horizon` e `respec`. Se o pedido não diz, usa o default do perfil (`profile/local.json`; no do Pedro: `completo` + `none`) e mostra isso no resumo do spec.
- Em iteração, o S1 vira *intake de mudança*: texto livre → entradas no `feedback.yaml`, mostradas antes de aplicar (§6).

### S2 — Pacote de skills

- **LLM propõe** os papéis: clear, single-target, finalizador, movimento, buffs de Spirit, utilidade/quebra/curse. Usa `tags` e descrições.
- **Código valida:**
  - compatibilidade com a arma do set (tags + restrição de arma);
  - suporte: `requireSkillTypes`/`excludeSkillTypes`, `gemFamily` única dentro da skill, ≤5 suportes, tier liberado no nível da faixa;
  - ≤10 skills simultâneas (**H** quanto à regra exata);
  - Spirit por nível (fontes de Spirit × reservas);
  - meta gems: não vão pro `.build` (**F**, spec) → viram texto.
- **Código ranqueia suportes:** pra cada skill, aplica o modelo de stats (S3) com e sem cada suporte compatível → top‑k com Δ estimado. O LLM escolhe entre os top‑k e escreve o `why`.
- **Linha do tempo de gemas:** faixas `[lvl_in, lvl_out]` respeitando tier (I → II → III) e o limite de skills simultâneas.
- **Botões do controle:** LLM, com as regras mnemônicas do spec (RT = repetição, LT+RT = golpe pesado, LB = escudo…).
- **Os tags das skills escolhidas viram a máscara de relevância do S3/S4** (ataque/spell, melee/projétil, tipo de arma, elemento, condições como "vs Heavy Stunned").

### S3 — Mods → stats

- **Tabela de regras** (`stats/rules/*.yaml`): regex → `stat`, `valor`, `condições`. Ex.:
  ```yaml
  - re: '^(\d+)% increased Damage with Two Handed Weapons$'
    stat: dmg.inc
    when: { weapon_hands: 2 }
  - re: '^(\d+)% more Damage against Heavy Stunned Enemies with Maces$'
    stat: dmg.more
    when: { weapon: mace, target: heavy_stunned }
  ```
- **Relatório de cobertura:** % das linhas de mod classificadas na região alcançável da classe. Linha desconhecida → o LLM propõe a regra → entra no YAML versionado depois de revisada. É o uso mais barato e com mais retorno do LLM no pipeline inteiro (o resultado fica cacheado).
- **Condições têm uptime**, ex. `target: heavy_stunned → u = 0.5 em boss` (**I**, configurável, registrado em `assumptions`).
- **Se o PoB headless funcionar (v2):** o S3 pode chamar o `ModParser` do PoB e a tabela de regras vira fallback.

### S4 — Otimizador da árvore

**O problema.** Escolher um subgrafo conexo que parte do nó inicial da classe, com no máximo N nós, maximizando um valor. Na literatura é o *prize-collecting Steiner tree com orçamento*: NP-difícil, e aqui pior porque o valor não é soma de prêmios (é não linear: dano multiplica, defesa tem retorno decrescente). Por isso heurística, não solver exato.

**Função objetivo (O):**

```
score(S) = α · ln D(S) + (1 − α) · ln E(S)      sujeito a pisos (EHP, mana)

D = base × (1 + Σ inc) × Π(1 + more) × (1 + Σ extra_as) × velocidade × C × P
    C = 1 + p_crit × (mult_crit − 1)       P = penetração/resistência
    mods condicionais entram × uptime
E = pool × mitigação(armour/evasão/block/res contra hit de referência do nível) × fator de recuperação
```

- `ln` dá retorno decrescente de graça e equivale ao "produto dano × sobrevivência" que o Cinder Anvil já usou (`D^α · E^(1−α)`).
- Hit de referência por nível: mesma tabela do PoB × 1,5 (mob) e × 4 (boss) usada no Cinder Anvil.

**Arquétipos (ponto de partida, O — calibrar com os builds existentes):**

| Arquétipo | α | Dano usado | Pisos | Observação |
|---|---|---|---|---|
| Tanque | 0,25 | DPS | dano ≥ 60% do perfil equilibrado | — |
| Equilibrado | 0,5 | DPS | — | Cinder Anvil |
| Dano por hit ("dano puro") | 0,75 | dano por hit, sem velocidade | EHP ≥ 70% do equilibrado | slams, Supercharged |
| DPS | 0,8 | dano × velocidade | EHP ≥ 70% do equilibrado | — |
| Crítico | 0,75 | DPS com `C` explícito | p_crit só de base da arma + ascendancy + skill (item não entra) | checagem de viabilidade antes de rodar; se depender de item, o guia avisa |

**Algoritmo:**
1. **Pré-processo:** grafo da árvore; remove nós banidos (mecânicas proibidas, keystones não aprovadas, nós que só servem pra Totem quando o build não usa totem — feito à mão no Cinder Anvil).
2. **Guloso marginal:** a partir do conjunto alocado S, BFS multi-origem; pra cada alvo (notable/keystone) calcula o caminho P e `(score(S ∪ P) − score(S)) / |P \ S|`. Os nós pequenos do caminho contam. Pega o melhor, repete até o orçamento.
3. **Busca local:** tira o ramo-folha de menor valor (k pontos) e recoloca os melhores k pontos; aceita se melhorar. Hill climbing; *simulated annealing* opcional se travar em ótimo local.
4. **Frente de Pareto:** roda com α ∈ {0,2 … 0,9} e entrega os pontos (D, E). O arquétipo escolhe; o guia mostra a vizinhança ("−8% de dano te dá +20% de EHP").
5. **Keystones** não entram automaticamente: o otimizador sinaliza "keystone X vale +Y" e o LLM/Pedro decidem, porque elas mudam regras que o modelo heurístico não captura direito.
6. **Opcional:** ILP (PuLP/OR-Tools) numa sub-região pra medir quão longe o guloso fica do ótimo. Só se os benchmarks mostrarem problema.

**Custo:** a árvore tem alguns milhares de nós (**H**, contar no ingest); BFS em Python é rápido o bastante. Se a busca local ficar lenta, o hot loop vai pra C.

### S5 — Sequência, atributos e checkpoints

- **Tabela nível → pontos** (nível + quests): extrair dos builds que já funcionaram (ex.: Cinder Anvil tem 3 pontos no lvl 10) e confirmar (**H** quanto à tabela completa do 1.0).
- **Ordem:** a cada nível, escolhe nós da fronteira do conjunto final que maximizam o score *daquele nível*. O α da campanha é mais alto (clear) e há pisos de mana/vida.
- **Checkpoints automáticos:** todo nó cujo valor depende de uma suposição **T** ganha um prazo — "decidir até o lvl X, antes de alocar o nó Y" — e uma rota alternativa pré-calculada. Generaliza o que foi feito à mão com o Infernal Cry.
- **Atributos:** linha do tempo de requisitos (gemas no nível da faixa + bases de gear do nível) → escolha gulosa de `+5 Str/Dex/Int` em cada nó de atributo pra zerar o déficit. Sai como `Escolha: +5 Strength` no comentário.
- **`weapon_set` 1/2:** a spec aceita 0–2 e o PoB mapeia `allocMode` (**F**). Na 0.5.0: `spec.weapon_set_allocation` (ex. `{"1": 6}`) faz um passe guloso por set depois da árvore normal (sem keystone nem jewel socket), pago do mesmo pool (`regular + max(set1, set2)`); sem esse campo, tudo fica no set 0. Os 24 pontos da campanha contam como pontos normais por padrão (99 + 24 = 123; `model.json` → `quest_points.mode`).
- **Por horizonte:** `endgame` pula a sequência por nível (só sugere ordem); `campanha` sequencia até o fim da campanha; com respec, cada era é sequenciada separadamente (§5).

### S6 — Ascendancy e gear

- **Ascendancy:** grafo pequeno (8 pontos, 4 trials) → enumera todas as combinações válidas e pontua com a mesma função. Brute force cabe.
- **Itens fora do escopo (decisão do Pedro).** O build não recomenda item, afixo nem unique, e não assume SSF nem trade.
- **O que continua, porque a árvore depende disso:**
  - **Restrições impostas pelo build:** tipo de arma por set, atributo das peças de armadura (ex.: bases de Str pro Heavy Armour), regras de ascendancy (ex.: body Normal do Smith). Vão como nota curta em `inventory_slots`.
  - **Gear de referência interno:** pra calcular os números, o modelo usa a base típica do tipo pedido no nível, sem afixos, tirada dos dados de bases. É determinístico e não aparece como recomendação.
- **Consequência:** os números do guia são **relativos** (comparar fases, variantes e arquétipos), não uma promessa de DPS/EHP absoluto.

### S7 — Validação

Checks (os que já existiam + spec oficial):
- JSON e schema da spec oficial; tipos; `weapon_set ∈ [0,2]`.
- IDs de passivo, gema, suporte e `inventory_id` existem no DataPack.
- Rota conexa **em ordem** (cada nó alcançável pelos anteriores); contagem por nível ≤ pontos disponíveis; 8 de ascendancy.
- Suportes: compatibilidade, família única por skill, ≤5, tier vs nível.
- ≤10 skills simultâneas; Spirit por nível.
- Nenhum déficit de atributo em nenhuma faixa.
- Nome versionado, sem colchetes no arquivo entregue.
- **Perfil de compatibilidade empírico:** conjunto de campos/formatos vistos em arquivos que **importaram no jogo** (corpus do Pedro). Campo ou formato novo = aviso.
- **Bisseção:** se o import falhar, `buildgen bisect` gera variantes removendo blocos (skills, slots, metade dos passivos…). Automatiza o que foi feito à mão com o v5A/B/C.

### S8 — Emissão

- `<Nome> vN - Completo.build` (`[1,100]`, `Ordem k/N · lvl · fase` no texto) e `<Nome> vN - Por Nivel.build`.
- Markup oficial nos textos: `<b>{…}`, `<red>{…}`; chaves soltas em texto de mod são removidas (o PoB faz o mesmo, **F**).
- **Código PoB** (XML → zlib → base64 com `+`→`-` e `/`→`_`, **F** do chat anterior): o Pedro cola no PoB desktop e vê o DPS/EHP de verdade. É o **oráculo manual da v1**.

### S9 — Guia

- Template Jinja2 com as seções que os guias já têm: Resumo → Como funciona → Ascendancy → Controle/skills/rotação → Checkpoints → Árvore (fases + somas) → Atributos → Defesa → Mana → Equipamento → Riscos → Opcionais → Arquivos → Apêndice nó a nó.
- **Código gera** todas as tabelas e números a partir do IR.
- **LLM escreve** só os blocos de prosa (como funciona, rotação, riscos), recebendo o IR como única fonte.
- **Lint:** número citado na prosa tem que existir no IR ou estar marcado **I**; toda afirmação de mecânica leva **F/I/T**.
- **Idioma:** o guia sai no idioma que o usuário pediu ou, se ele não disser, no idioma em que escreveu (a IA detecta e grava em `spec.lang`; o perfil pode fixar um padrão).
  - Os rótulos fixos das tabelas vêm de `locales/<lang>.json`. O repo traz `en` e `pt-BR`.
  - Pra outro idioma, a IA traduz o `en.json` pra `builds/<slug>/locales/<lang>.json`, e o CLI valida que as chaves batem.
  - Nomes de nós, gemas e mecânicas ficam como estão nos dados (inglês), igual aos guias atuais. Se o cliente do jogo estiver traduzido, os nomes na tela podem ser outros (**H**: o snapshot só tem os nomes em inglês).
  - A legenda F/I/T é traduzida; as letras não mudam.

### S10 — Revisão (subagente)

- Recebe só `BuildSpec`, `BuildIR`, `guia.md` e o relatório do S7 — **não** o histórico de raciocínio, pra não avaliar o próprio trabalho.
- Checklist: guia contradiz o IR? mecânica afirmada sem fonte? checkpoint sem rota alternativa? gema fora de faixa? pisos do arquétipo respeitados? algo que o Pedro já disse que não gosta (trap/mine/veneno)?

### S11 — Iteração

Não é uma etapa do fluxo: é o ciclo inteiro rodando de novo sobre uma versão existente. Detalhado na §6.

---

## 5. Horizonte e política de respec

São dois eixos independentes do spec.

### Horizonte

| Modo | O que otimiza | Sequência por nível | Saídas |
|---|---|---|---|
| `endgame` | Só a árvore no `to_level` | Não; só sugere o que pegar primeiro | `Completo.build`; guia sem as seções de campanha |
| `campanha` | Do `from_level` ao fim da campanha (~lvl 63 nos builds atuais; valor exato **H**) | Sim | `Por Nivel` + `Completo` até o fim da campanha; seção "como seguir depois" |
| `completo` | Do `from_level` ao `to_level` | Sim | Como hoje (Completo + Por Nível) |

`from_level > 1` indica um personagem que já existe; o estado real dele vem do `character.yaml` (§6).

### Política de respec

| Política | Modelo | Algoritmo | Quando faz sentido |
|---|---|---|---|
| `none` | 1 era; a árvore de cada nível é prefixo da do nível seguinte | Gera K árvores finais candidatas (Pareto + perturbação), sequencia cada uma e fica com a melhor **nota combinada** de leveling + endgame | O padrão dos seus builds |
| `pontos` | N eras separadas por momentos de respec; dentro de cada era, sem respec | Planejamento de trás pra frente (abaixo) | Skill de leveling diferente da de endgame; fim da campanha |
| `livre` | Uma árvore ótima por fase | Otimiza cada fase sozinha; só informa o custo | Limite superior: mostra quanto a restrição "sem respec" está custando |

**Melhoria no `none` (O):** hoje a sequência é feita *dentro* da árvore final, que é escolhida pensando só no endgame, então o leveling sai prejudicado. Com a nota combinada `Σ_fase w_fase · score_fase(prefixo)`, a árvore final escolhida também nivela bem, e o guia mostra a troca: "essa árvore final perde X% de dano em relação ao endgame puro e ganha Y% no ato 2".

**Respec em pontos — modelo:**
- **Era `e`:** faixa de níveis, orçamento de pontos, árvore `T_e` e `SkillPlan` próprio. O S2 roda por era, porque o motivo mais comum de respec é trocar a skill principal.
- **Transição:** nós devolvidos `R = T_e \ T_{e+1}`; custo = `Σ gold(nível, tipo de nó)`.
- **Nota:** `Σ_e w_e · score_e − λ · custo_normalizado`, com `max_nodes_per_respec` como limite rígido.
- **De trás pra frente:**
  1. Otimiza a última era (endgame) sem restrição.
  2. Otimiza a era anterior com bônus pros nós que já estão na árvore da era seguinte e penalidade λ por nó que vai precisar devolver.
  3. Repete até a primeira era.
  4. Confere os limites e o custo total.
- **`auto: k`:** os candidatos a momento de respec são o fim da campanha, os níveis dos trials, os níveis em que a skill principal troca e itens-chave declarados no spec. O gerador escolhe os k de maior ganho por gold.

**Custo de respec:**
- **F:** é pago em gold e o custo por ponto sobe com o nível do personagem.
- **H:** os valores do 1.0. Os números que circulam são do early access, e a GGG anunciou redução depois. Há relato de que nós de atributo custam metade; também não verificado.
- **Implementação:** `respec_cost.py` com curva configurável, calibrada com 2–3 valores lidos no jogo (o Hooded One mostra o custo por ponto).

**Saídas com respec:**
- **Um `.build` por era** (O: é o caminho seguro): `<Nome> vN - Era 1 Campanha.build`, `<Nome> vN - Era 2 Endgame.build`.
- **H a testar:** um único `Por Nivel.build` com `level_interval [a,b]` fechando os nós devolvidos no nível do respec. Se o planner respeitar o limite superior, vira opção.
- **No guia:** seção "Respec no lvl X" com os nós a devolver, os nós a pegar, o gold estimado, as gemas que trocam e um checklist.

**Combinações que viram modos próprios:**
- **`endgame` + `from_level > 1` + respec = migração:** "meu personagem está no 70 e quero a versão endgame: o que devolvo e quanto custa?"
- **`none` + `from_level > 1` = revisão com prefixo travado:** o que foi feito à mão no Cinder Anvil.

---

## 6. Iteração

Princípio: o gerador funciona como um **build system**. Cada build é um workspace versionado; cada pedido ou feedback vira uma mudança estruturada; só as etapas afetadas rodam de novo; e a regeneração muda o mínimo por padrão.

### 6.1 Workspace por build

```
builds/cinder-anvil/
  spec.yaml          # estado atual do pedido (git)
  locks.yaml         # decisões aceitas que a regeneração não pode desfazer
  feedback.yaml      # log estruturado de feedback e pedidos
  character.yaml     # estado real do personagem: nível, versão seguida, desvios
  CHANGELOG.md
  versions/v1..vN/   # ir.json, .build, guia.md, pob.txt, report.json, diff.md
```

Preferências do usuário ficam em `profile/local.json`, fora do git; o repo traz só `profile/example.json`. No caso do Pedro: sem trap/mine, não gosta de veneno, evasão pura em vez de híbrido, controle, guia em PT-BR com F/I/T, `completo` + `none` como default. Todo spec novo herda o perfil e pode sobrescrever.

### 6.2 Feedback estruturado

```yaml
- id: fb-007
  date: 2026-12-17
  level: 16
  kind: mecanica_refutada   # mecanica_confirmada | mecanica_refutada | preferencia | nao_gostei | pedido | bug_import | patch
  text: "Shades não copiam ataque de arco"
  effects: { assumption: shades_copy_bow, value: false, label: F(jogo) }
```

O LLM traduz o texto livre em entradas, mostra antes de aplicar, e o código aplica. Mecânica confirmada ou refutada no jogo também vai pro `knowledge/mechanics.yaml` global; o subagente de mecânica consulta esse arquivo antes de pesquisar.

### 6.3 Mapa de invalidação (o que roda de novo)

| Mudança | Reroda |
|---|---|
| Texto, nome, botão do controle | S8–S10 |
| Suporte ou gema | S2, S7–S10 (S4 só se a máscara de relevância mudar) |
| Suposição (uptime, mecânica) | S3 em diante |
| Arquétipo, α, pisos | S4 em diante |
| Horizonte ou política de respec | S4 em diante |
| Arma, classe, ascendancy, tipo de defesa | S2 em diante (quase tudo) |
| Patch / novo commit do PoB | S0 em diante, com migração (6.6) |
| Falha de import | S7/S8 (bisseção) |

Implementação: cada etapa declara suas entradas; o hash delas vira chave de cache (`stage_hashes` no IR). Mesmo princípio do `make`.

### 6.4 Mudança mínima e locks

- **Estabilidade:** na regeneração, a nota ganha um termo `−μ · |T_nova Δ T_anterior|`. μ alto pra ajustes ("troca esse suporte", "mais vida no ato 3"); μ baixo pra "refaz pensando em Y". O `diff.md` diz quanto a mudança custou: "N nós trocados, M antes do seu nível atual".
- **Locks:** nós, gemas e botões fixados ou proibidos. Um lock é criado quando você aceita algo ou diz "não mexe". Sempre é respeitado; se um lock impede o pedido, o gerador diz **qual** lock está no caminho em vez de ignorá-lo.

### 6.5 Estado do personagem

- **Entrada mais simples (default):** "estou no lvl X seguindo a vN" + desvios ("não peguei o nó Y").
- **Alternativas:** código PoB do personagem importado no PoB desktop, ou link da árvore do site. O link já veio vazio antes; é **H** se funciona.
- **Como a política de respec age:**
  - **`none`:** o que está alocado até o nível atual é imutável (restrição rígida).
  - **Com respec:** a alocação atual é o ponto de partida, cada diferença custa gold, e o gerador compara "respec agora" com "respec no próximo ponto planejado".

### 6.6 Patch do jogo

Novo commit do PoB → diff da árvore e das gemas (nós removidos ou renomeados, stats alterados, gemas novas). Os nós afetados ficam marcados no IR; a reotimização roda com os locks; o changelog ganha a entrada "patch X.Y".

### 6.7 O que cada iteração entrega

- Nova versão completa em `versions/vN+1/` (as antigas ficam).
- `diff.md`: nós que entram e saem, gemas, checkpoints resolvidos, números antes e depois.
- Seção "Revisões" no guia, acumulando como a "Revisão pós-ato 1" do Cinder Anvil.
- Nome versionado (contorna o cache do planner).

---

## 7. Portabilidade: qualquer IA com o repo ou o zip

**Requisito:** alguém baixa o repo (ou recebe o zip), abre numa IA qualquer e pede "faz uma build de X". A IA precisa conseguir sem ajuda do autor.

### 7.1 Princípio: o CLI é o contrato, a IA é o motorista

- **O gerador nunca chama um LLM.** Sem API key e sem fornecedor fixo. Tudo que é cálculo, grafo, validação e renderização é Python determinístico.
- **O julgamento da IA entra como arquivo**, e o CLI valida:

| Ponto de julgamento | Arquivo que a IA escreve | O que o CLI faz antes | O que o CLI faz depois |
|---|---|---|---|
| Descoberta (S1a) | `preferences.json` + respostas | `buildgen elicit` escolhe as perguntas que mais mexem no ranking | recusa `recommend` sem `confirmed: true`; ranqueia; aponta a pergunta que mais separa |
| Brief (S1) | `spec.json` | `buildgen new` gera o esqueleto com defaults do perfil | valida schema e campos `inferred` |
| Pacote de skills (S2) | `decisions/skills.json` | `buildgen skills --suggest` lista candidatos ranqueados | compatibilidade, tiers, limites, Spirit |
| Regra de mod nova (S3) | `rules_proposed.json` | `buildgen coverage` lista linhas sem regra | testa a regex contra os textos reais |
| Keystone / ponto do Pareto | `decisions/tree.json` | `buildgen optimize` mostra as opções com números | reroda a partir do S4 |
| Prosa do guia (S9) | `prose/*.md` | o template marca os blocos `<!-- PROSE:id -->` | lint: números existem no IR, F/I/T presente |
| Revisão (S10) | `review.json` | `buildgen review --packet` gera o pacote | registra os achados no workspace |
| Feedback (S11) | `feedback.json` | — | aplica e invalida as etapas afetadas |

### 7.2 `buildgen next`: o fluxo mora no CLI

- Lê o estado do workspace e responde: **etapa atual**, **comando a rodar**, **arquivo a escrever + schema**, **se é hora de perguntar algo ao usuário**.
- Uma IA fraca não precisa lembrar as 12 etapas; basta chamar `next` em loop. Um humano sem IA também consegue usar assim.
- Todo erro de validação diz **o que** corrigir e **em qual arquivo**, em texto que dá pra seguir sem ler o código.
- **Travas de confirmação:** o `next` não avança sem a confirmação explícita do usuário em quatro pontos: perfil de preferências (S1a), conceito escolhido (S1a), spec com campos inferidos (S1) e keystone/ponto do Pareto (S4). A confirmação fica gravada no arquivo (`confirmed: true` + o texto que o usuário respondeu), então uma IA não consegue "pular" a pergunta sem deixar rastro.

### 7.3 Arquivos de entrada pra IA

| Arquivo | Pra quem | Conteúdo |
|---|---|---|
| `AGENTS.md` (raiz) | qualquer agente de código | Fonte da verdade: fluxo, regras (IDs, F/I/T, nomes, sem inventar mecânica), quando parar e perguntar, "rode `buildgen selftest` e depois `buildgen next`" |
| `CLAUDE.md` | Claude Code | Uma linha: "siga o AGENTS.md" (há relato de que o Claude Code não carrega `AGENTS.md` sozinho; **H**) |
| `skills/poe2-buildgen/SKILL.md` | IAs com suporte a Agent Skills | Descrição curta + "siga o AGENTS.md" + os comandos principais; zero lógica própria |
| `README.md` | humanos | O que é, requisito mínimo, a frase pra colar na IA |
| `prompts/roles/*.md` | qualquer IA | Os papéis de revisor e de pesquisador de mecânica (§9) |
| `prompts/schemas/*.json` | qualquer IA | Schema de cada arquivo de decisão |

O conteúdo vive só no `AGENTS.md`; os outros apontam pra ele, pra não divergirem.

### 7.4 Dependências e ambiente

- **Python ≥ 3.10, só biblioteca padrão.** Motivo: os sandboxes de execução de código dos chats costumam não ter internet nem `pip`. Por isso, sem pydantic, jinja2 nem pyyaml.
- **Em disco tudo é JSON** (YAML não é stdlib). Os exemplos em YAML neste documento são só pra leitura; `spec.yaml`, `locks.yaml` etc. são `.json` de verdade.
- Templates com `string.Template`; validação com dataclasses + um validador de schema próprio e pequeno.
- **Extras opcionais**, detectados em runtime e nunca obrigatórios: `pulp` (ILP) e PoB headless (§8).
- **`buildgen selftest`:** confere a versão do Python, a integridade do snapshot e roda um teste golden em segundos. É o primeiro comando do `AGENTS.md`.

### 7.5 Dados embarcados

- `data/snapshot/<commit>/` traz o DataPack já processado (JSON comprimido). Funciona offline.
- `buildgen ingest` só pra atualizar, quando houver patch e internet.
- **Licença:** o PoB é MIT (**F**); os dados do jogo são © GGG, como diz o cabeçalho dos arquivos do PoB (**F**). Redistribuir dado derivado com atribuição, como o próprio PoB faz; **H** quanto a exigências além disso.

### 7.6 Requisito mínimo da IA

- **Precisa:** ler arquivos e executar Python.
- **IA só de chat, sem execução:** não roda o gerador. Fallback documentado: o usuário roda os comandos e cola as saídas; o `next` torna isso viável, mas é lento.
- **Subagentes:** opcionais (§9).

### 7.7 Nada pessoal no repo

- Perfil do usuário em `profile/local.json` (gitignored); o repo traz `profile/example.json`.
- **Idioma:** código, `AGENTS.md`, docs, mensagens do CLI e schemas em **inglês**. Só o guia gerado sai no idioma do usuário (§4, S9).
- Entrada (`controller | keyboard`), mecânicas proibidas e defaults de horizonte e respec são parâmetros do perfil.
- `builds/` é gitignored. `examples/` traz 1–2 builds de referência (ex.: Cinder Anvil), que também servem de teste golden.
- **`buildgen package`** gera o zip distribuível: sem `builds/`, sem `profile/local.json`, sem cache.

### 7.8 Desenvolvimento aqui antes do GitHub

- O workspace daqui expira (até ~30 dias, às vezes menos). Ao fim de cada sessão de trabalho: `buildgen package` → zip entregue no chat, e os docs de design atualizados no projeto.
- Criar o repo cedo, mesmo privado, elimina esse risco.

---

## 8. Avaliador: heurístico vs PoB headless

**Recomendação:** híbrido. Heurístico dentro da busca; PoB pra conferir os finalistas.

| | Heurístico próprio | PoB headless |
|---|---|---|
| Precisão | Aproximada; erra interações, conversões, condicionais | A do PoB (que também não é o jogo: ex. aftershock) |
| Velocidade | µs–ms por avaliação → cabe na busca | **H**: segundos por recálculo; não cabe dentro da busca |
| Dependências | Só Python | LuaJIT + módulos Lua; `lcurl` é stubado pelo wrapper (**F**) |
| Risco | Nenhum | Executa código de terceiro; autorizado pelo Pedro, só em sandbox, e o gerador continua funcionando sem ele |
| Manutenção | Tabela de regras cresce a cada patch | Vem de graça com o commit do PoB |

**Escolha a alternativa (só PoB) quando:** o spike mostrar avaliação < ~100 ms. Aí dá pra usar o PoB dentro da busca local (não no guloso inicial) e o heurístico vira só pré-filtro.

**Spike (v2):** rodar `HeadlessWrapper.lua` com LuaJIT, carregar o XML de um build nosso, ler `build.calcsTab.mainOutput` (ou equivalente), medir tempo e comparar com o heurístico nos builds existentes. O resultado calibra os α e as regras do S3.

---

## 9. Instruções pra IA, skill e papéis

**Uma fonte de instruções só (`AGENTS.md`)**, com `docs/` de apoio: `build-format.md` (spec oficial + lições da §1), `guide-style.md` (estrutura e tom dos guias), `archetypes.md`, `input-layouts.md` (controle/teclado). O `SKILL.md` e o `CLAUDE.md` só apontam pra ele (§7.3).

Separar em várias skills (dados / formato / guia) só faria sentido se fossem reusadas fora deste fluxo. Não é o caso.

**Papéis: subagente onde existir, pacote auto-contido onde não:**

| Papel | Quando | Por que isolar |
|---|---|---|
| `poe2-reviewer` | sempre, no fim (S10) | Avaliação independente; não herda o viés de quem montou |
| `poe2-mechanics` | sob demanda, quando surge pergunta de mecânica ("Shades copiam ataque de arco?", "Manifest Weapon reserva quanto de Spirit?") | Leitura pesada de dados + web; devolve resposta curta com F/I/T e fonte, sem poluir o contexto principal |
| fan-out de pacotes (opcional) | quando o Brief deixa duas ideias de skill **qualitativamente** diferentes (ex.: Rolling Slam vs Earthquake como clear) | Cada um roda o pipeline inteiro em paralelo; o principal compara as frentes de Pareto |

Variar só o arquétipo (tanque vs DPS) **não** pede subagente: é o mesmo script com outro α.

**Como um papel roda em cada IA:**
- **Com subagente** (Claude, Codex e outros): a IA cria o subagente com `prompts/roles/<papel>.md` + o pacote gerado pelo CLI.
- **Sem subagente:** `buildgen review --packet` gera um único arquivo auto-contido (spec + IR + guia + checklist). A IA avalia esse pacote como se fosse do zero, ou o usuário cola numa conversa nova. A revisão perde um pouco de independência, mas continua existindo.
- **Pesquisador de mecânica sem subagente:** a IA consulta `knowledge/mechanics.json` e os dados do snapshot (`buildgen lookup "<termo>"`) antes de ir pra web, e registra a resposta com F/I/T e fonte.

---

## 10. Layout do repo

```
poe2-buildgen/
  AGENTS.md                      # fonte da verdade pra qualquer IA (§7.3)
  CLAUDE.md                      # aponta pro AGENTS.md
  README.md                      # pra humanos
  pyproject.toml                 # Python ≥ 3.10, só stdlib; pulp e PoB headless opcionais
  skills/poe2-buildgen/SKILL.md  # padrão Agent Skills; aponta pro AGENTS.md
  docs/                          # build-format, guide-style, archetypes, input-layouts
  prompts/roles/                 # reviewer.md, mechanics.md
  prompts/schemas/               # schema de cada arquivo de decisão
  buildgen/
    cli.py                       # buildgen selftest|next|elicit|recommend|new|build|skills|coverage|optimize|feedback|lock|respec-plan|review|lookup|diff|validate|bisect|package|ingest
    recommend/ features.py catalog.py elicit.py match.py discriminate.py
    ingest/   lua_table.py tree.py gems.py bases.py
    model/    spec.py ir.py      # pydantic: BuildSpec, BuildIR
    stats/    rules/*.yaml classify.py score.py coverage.py
    tree/     graph.py optimize.py local_search.py pareto.py sequence.py attributes.py eras.py respec_cost.py
    iterate/  changes.py invalidate.py stability.py locks.py character.py migrate.py diff.py
    skills/   compat.py rank_supports.py timeline.py spirit.py
    asc/      enumerate.py
    emit/     build_file.py pob_code.py guide.py templates/guide.md.j2
    validate/ schema.py checks.py compat_profile.py bisect.py
  data/snapshot/<pob-commit>/    # DataPack processado e versionado (offline)
  data/cache/                    # gitignored
  corpus/imported_ok/            # .build que comprovadamente importaram no jogo
  profile/example.json           # modelo; o perfil real fica em profile/local.json (gitignored)
  knowledge/mechanics.json       # mecânicas confirmadas/refutadas, com fonte e F/I/T
  knowledge/archetypes.json      # anotações curadas por conceito (sensação, dificuldade), com F/I/T
  knowledge/questions.json       # banco de perguntas da descoberta, com mapeamento resposta → pesos
  builds/<slug>/                 # um workspace por build (§6.1), gitignored
  examples/                      # builds de referência (ex.: Cinder Anvil)
  tests/golden/                  # examples/ como regressão
```

Fluxo típico:

```bash
buildgen selftest                                                # ambiente ok?
buildgen next cinder-anvil                                       # próximo passo + arquivo a escrever
buildgen new cinder-anvil --brief brief.md                       # spec.json (herda o perfil)
buildgen build cinder-anvil                                      # roda só as etapas invalidadas → versions/vN
buildgen feedback cinder-anvil "lvl 34: Earthquake lento, tira"  # vira entrada no feedback.yaml
buildgen lock cinder-anvil --node armour35 --gem SkillGemRollingSlam
buildgen build cinder-anvil --stability alta                     # mudança mínima + diff.md
buildgen respec-plan cinder-anvil --auto 1                       # simula 1 respec e mostra ganho × gold
buildgen diff cinder-anvil v3 v4
buildgen bisect cinder-anvil v4                                  # quando o import falha
```

---

## 11. Ordem de implementação

| # | Entrega | Critério de pronto |
|---|---|---|
| 1 | Snapshot de dados embarcado + `selftest` + workspace por build + spec/IR + emissor + validador + cache por etapa, tudo só com stdlib (aproveitando `gen.py`/`validate.py`/`assemble.py`) | Converter os `.build` atuais → IR → `.build` de novo dá diff semântico vazio; mudar só o texto do guia não reroda o otimizador |
| 2 | Tabela de regras de mods + relatório de cobertura | ≥ 95% das linhas de mod da região de Warrior e Shadow classificadas |
| 3 | Otimizador + sequenciador + atributos, horizontes `endgame` e `completo` com `none` | **Benchmark:** pra cada build do projeto, spec → otimizador; score ≥ o da rota manual no mesmo orçamento, sem déficit de atributo |
| 4 | Checker de gemas + ranker de suportes + Spirit | Reproduz as escolhas de suporte dos guias ou explica a diferença |
| 5 | Template do guia + prosa LLM + lint + revisor | Guia gerado para o Cinder Anvil sem divergência com o IR |
| 6 | Iteração: feedback, locks, estabilidade, `character.yaml`, diff, bisseção | Refaz a "revisão pós-ato 1" do Cinder Anvil com zero nós alterados antes do nível atual e diff legível |
| 7 | Eras de respec + custo + horizonte `campanha` + migração | Pra um build existente, compara `none` com 1 respec no fim da campanha e mostra ganho × gold |
| 8 | Spike PoB headless | Tempo por avaliação medido; decisão sobre a §8 |
| 9 | Descoberta: catálogo de conceitos + banco de perguntas + `elicit` + travas + `recommend` + semente com os builds existentes | Com 5 pedidos vagos de teste ("magia + rápido", "tanque que bate forte", "invocador preguiçoso"…): no máximo ~8 perguntas no total, o perfil confirmado bate com o que a pessoa quis dizer, e o top 3 inclui o que um jogador experiente escolheria; você avalia |
| 10 | `AGENTS.md` + `SKILL.md` + papéis + `next` + `package` | **Teste cego:** conversa nova, sem este projeto, só com o zip, sai de um pedido vago, chega num build e faz uma iteração nele; idealmente repetir em outra IA |

A estrutura de iteração (workspace, versões, hash por etapa) entra no passo 1. Adaptar isso depois em cima de scripts que assumem "gera tudo do zero" é o retrabalho mais caro do projeto. Pelo mesmo motivo, "só stdlib" vale desde o primeiro arquivo: tirar dependência depois é chato.

O `next` não precisa esperar o passo 9: ele cresce junto, uma etapa por vez, e serve de teste de integração do fluxo.

O benchmark do passo 3 é o que diz se o otimizador presta: os builds feitos à mão são a referência.

---

## 12. Riscos

| Risco | Tipo | Mitigação |
|---|---|---|
| Modelo heurístico ranqueia errado (interações, conversão, condicionais) | I | Oráculo PoB (manual na v1, headless na v2); calibração nos builds existentes |
| Formato `.build` é "Experimental" e muda | F | Perfil de compatibilidade + corpus de imports + bisseção |
| Dados do PoB atrasam em relação ao patch | F | Commit fixado e registrado no IR e no guia |
| Uptime de condições é chute | I | Fica em `assumptions`, aparece no guia, vira checkpoint quando pesa |
| Keystones e mecânicas que mudam regra | I | Não entram automaticamente; decisão explícita |
| LLM inventando mecânica na prosa | I | Prosa só a partir do IR, lint de números, F/I/T obrigatório, revisor |
| Ótimo local do guloso | I | Busca local + ILP opcional pra medir a distância |
| Números absolutos dependem de item, que está fora do escopo | F | Gear de referência fixo; guia apresenta números como comparação relativa |
| Workspace daqui expira antes de subir pro GitHub | F | Zip ao fim de cada sessão; criar o repo cedo |
| IA mais fraca se perde no fluxo ou inventa mecânica | I | `next` dirige o fluxo; julgamentos só em arquivo validado; lint da prosa; papel de revisor |
| Snapshot de dados desatualizado num zip antigo | F | `selftest` mostra o commit e a data do snapshot e avisa se for velho |
| Redistribuição de dados do jogo | H | Atribuição a GGG e ao PoB; mesmo modelo do PoB |
| Recomendação ruim no começo (catálogo com poucas anotações, proxies de "sensação" fracos) | I | Mostra a confiança de cada recomendação; semente com builds jogados; feedback calibra |
| Pedido pequeno reembaralhando a árvore inteira | I | Termo de estabilidade μ + locks + diff com contagem de nós trocados |
| Curva de custo de respec do 1.0 desconhecida | H | Curva configurável calibrada com valores lidos no jogo |
| `.build` único com eras (limite superior do `level_interval`) não testado | H | Default: um arquivo por era |
| `knowledge/` acumulando coisa desatualizada após patch | I | Cada entrada guarda o commit/patch; patch novo marca tudo pra reconferir |

---

## 13. Decisões em aberto (suas)

1. ~~Onde roda?~~ Resolvido: desenvolvido aqui, depois vai pro GitHub; usado por qualquer IA com o repo ou o zip (§7).
2. ~~Executar o PoB headless?~~ Resolvido: pode, em sandbox (§8).
3. ~~SSF ou trade?~~ Resolvido: itens fora do escopo (§4, S6).
4. ~~Controle sempre?~~ Resolvido: vira parâmetro do perfil (`controller` | `keyboard`).
5. **Repo:** criar `PedroVCorsino/poe2-buildgen` (privado) pra fonte da verdade?
6. **Custo de respec:** quanto o Hooded One cobra por ponto no seu nível atual? Com 2–3 leituras em níveis diferentes dá pra ajustar a curva.
7. ~~Seu perfil?~~ Resolvido: `completo` + `none`, sem trap/mine, controle, evasão pura quando for Dex, guia no idioma do pedido.
8. ~~Idioma do repo?~~ Resolvido: projeto em inglês; o guia sai no idioma pedido ou usado pelo usuário (§4, S9).
