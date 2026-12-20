# Cinder Anvil — Warrior Smith of Kitava · PoE2 1.0

<!-- PROSE:summary -->
> **Resumo:** o filho do ferreiro como **tank que bate forte**. O **martelo 2H** no set 1 faz o dano com slams. O **escudo** no set 2 dá o Raise Shield e o Resonating Shield (bloqueio + quebra de armour). Tudo gira em torno do **Heavy Stun**: ele liga Skullcrusher, Overheating Blow, Flare, Perfect Opportunity e a Glory do Hammer of the Gods. O fogo vem de **Forged in Flame** (Stunforged), **Fire Attunement**, **Herald of Ash**, **Infernal Cry** e Burning Strikes. A defesa é armour pura com body **Normal**, Heavy Armour, Prism Guard e o Smith. **Sem respec do lvl 1 ao endgame**: a campanha fecha no lvl ~63 com 84 pontos, e o plano completo tem 119.
>
> **Revisão pós-ato 1 (lvl 16, 30 de Spirit).** No jogo, Rolling Slam + Herald of Ash fazem o clear e funcionam no boss. O A finaliza de perto e o Molten Blast de longe. Saíram Earthquake (lento), Molten Forge (esquecida na prática) e Volcanic Fissure (vira teste no 22). Nada mudou na árvore. **(T)**

<!-- GEN:source -->
> Gerado pelo poe2-buildgen a partir dos dados do Path of Building PoE2 (snapshot `01b8050`), versão v1 da build. Tabelas, níveis e somas saem do mesmo IR que gera os `.build`.

> **F** = está nos dados · **I** = estimativa/inferência · **T** = só testando no jogo.
<!-- /GEN -->

---

## 1. Como a build funciona

<!-- PROSE:how_it_works -->
**Heavy Stun → tudo:**
- **Boneshatter** (A) aplica Heavy Stun. Ao aplicar: solta um shockwave, gera **Endurance** (Enduring Impact) e **Glory** (Hammer of the Gods), e com o **Stunforged** o alvo passa a dar **Forged in Flame** quando é acertado. **(F)**
- **Forged in Flame:** slams ganham **+25% do dano como fogo**. Todo o dano pesado da build é slam: Rolling Slam, Supercharged Slam, Hammer of the Gods, Leap Slam e Forge Hammer. **(F)**
- **Infernal Cry** consome a Endurance e liga o **Flare** (+15% de todo o dano como fogo por 8s). Também empodera os próximos ataques: +43% do dano como fogo na gema 14. **(F)**
- Contra inimigo em Heavy Stun, os bônus da árvore se somam **(F)**:
  - **Skullcrusher:** 20% **more** de dano com martelo.
  - **Overheating Blow:** +25% do físico como fogo.
  - **Smash:** +40% de dano melee.
  - **Perfect Opportunity:** dano **Lucky** (rola duas vezes e pega o maior).
  - **Rolling Slam:** 50% more. **(F)**

**Os dois sets:**
- **Set 1 (martelo 2H)** faz todo o dano.
- **Set 2 (escudo)** existe pra defesa: Raise Shield (LB) e Resonating Shield (LT+LB). O martelo 1H do set 2 só ocupa a mão, porque nenhuma skill usa ele.
- **Qualquer set:** Molten Blast, Infernal Cry, Armour Breaker e Herald of Ash aceitam martelo 1H e 2H, então não forçam troca. **(F)**
- **Finalizar:** de perto com o **A** (Boneshatter), de longe com o **X** (Molten Blast).

---

## 2. Ascendancy — Smith of Kitava

<!-- GEN:ascendancy -->
| Trial (lvl, **T**) | Nós | Efeito (F) |
|---|---|---|
| 1º (~25) | **Smith's Masterwork** (grátis), **Leather Bindings**, **Tantalum Alloy** | Smith's Masterwork: Can only use a Normal Body Armour; +200 to Armour for each Connected Notable Passive Skill Allocated · Leather Bindings: Body Armour grants regenerate 3% of maximum Life per second · Tantalum Alloy: Body Armour grants +75% to Fire Resistance |
| 2º (~40) | **Strength**, **Living Weapon** | Strength: 5% increased Strength · Living Weapon: Grants Skill: Manifest Weapon |
| 3º (~55) | **Fire Resistance**, **Coal Stoker** | Fire Resistance: +8% to Fire Resistance · Coal Stoker: Modifiers to Fire Resistance also grant Cold and Lightning Resistance at 50% of their value |
| 4º (~68) | **Kitavan Engraving**, **Flowing Metal** | Kitavan Engraving: Body Armour grants 15% increased maximum Life · Flowing Metal: Body Armour grants +50% of Armour also applies to Elemental Damage |
<!-- /GEN -->

---

## 3. Skills, suportes e controle

<!-- GEN:skills -->
| Botão | Skill | Níveis | Suportes |
|---|---|---|---|
| **A** | **Boneshatter** | 1+ | Stunforged, Enduring Impact I (1–9), Enduring Impact II (10+), Stun I (3–9), Stun II (10+), Close Combat I (6+), Heavy Swing (10+) |
| **RT** | **Rolling Slam** | 1+ | Execute I, Fire Attunement (1–40), Magnified Area I (1–5), Magnified Area II (6+), Aftershock II (10+), Efficiency I (41+), Fist of War I (1–5), Fist of War II (6+) |
| **sem botão** | **Herald of Ash** | 10+ |  |
| **X** | **Molten Blast** | 14+ | Fire Mastery, Elemental Armament I, Magnified Area I |
| **Y** | **Infernal Cry** | 6+ |  |
| **RB** | **Armour Breaker** | 6+ | Armour Demolisher I, Armour Explosion |
| **LT+LB** | **Resonating Shield** | 14+ | Rapid Attacks II, Mana Leech, Vanguard II |
| **LT+RT** | **Perfect Strike** | 14–40 | Window of Opportunity I, Perfected Endurance, Elemental Penetration, Efficiency I |
| **LT+B** | **Leap Slam** | 22–51 | Crater, Relentless Stun, Opening Move |
| **LT+X** | **Forge Hammer** | 31+ | Elemental Armament II, Aftershock I |
| **LT+RT** | **Supercharged Slam** | 41+ | Fire Attunement, Burgeon II, Heft, Concentrated Area, Efficiency II |
| **LT+Y** | **Hammer of the Gods** | 52+ | Glorious Carnage, Execute II, Close Combat II |
<!-- /GEN -->

### Layout do controle

<!-- GEN:controls -->
| Botão | Skills por nível |
|---|---|
| **A** | Boneshatter (1+) |
| **X** | Molten Blast (14+) |
| **Y** | Infernal Cry (6+) |
| **RB** | Armour Breaker (6+) |
| **RT** | Rolling Slam (1+) |
| **LT+B** | Leap Slam (22–51) → livre (52+) |
| **LT+X** | Forge Hammer (31+) |
| **LT+Y** | Hammer of the Gods (52+) |
| **LT+RT** | Perfect Strike (14–40) → Supercharged Slam (41+) |
| **LT+LB** | Resonating Shield (14+) |
| **sem botão** | Herald of Ash (10+) |
<!-- /GEN -->

### Rotação

<!-- PROSE:rotation -->
**Mnemônicos:** RT = repetição (gatilho). LT+RT = golpe pesado. LB = escudo, com ou sem LT. B = movimento (rolagem / Leap Slam). **Raise Shield** fica no LB (botão padrão do escudo, não é gema).

**Mana Leech no Resonating Shield:** o leech efetivo cai com o nível (8% no 30, ~2% no 62, ~0,5% no 83). Ele ajuda no começo; no endgame quem segura é o mana flask. **(I)**

- **Mapa:**
  - RT (Rolling Slam) limpa; o Herald of Ash explode o que morre com overkill.
  - Sobrou mob quase morto: **A** (Boneshatter) se estiver perto, **X** (Molten Blast) se estiver longe.
  - Rare: RB (Armour Breaker) → A até o Heavy Stun.
  - Em pack grande ou com escolta: segure o LT+RT (Supercharged Slam, 41+).
- **Boss (simplificada):**
  1. **RB** (Armour Breaker) quebra a armour.
  2. **A** (Boneshatter) até o Heavy Stun.
  3. **LT+RT** (Perfect Strike / Supercharged Slam), intercalando com RT (Rolling Slam).
  4. **A cada 8s:** LT+X (Forge Hammer) → Y (Infernal Cry). O grito estilhaça o martelo e liga o Flare. **(F)**
  5. **LT+Y** (Hammer of the Gods) quando a Glory acender.
  6. RB de novo quando a quebra acabar.
  - **Ataque grande chegando:** segure **LT+LB** (Resonating Shield). Ele bloqueia, continua quebrando a armour e segura o Heavy Stun.
  - **LT+B** (Leap Slam, até o 51) só pra entrar ou voltar pro boss. Ele **consome** a quebra pra dar +500% de stun naquele golpe, então depois dele use o RB de novo. **(F)**
- **Golpe grande:** LB (Raise Shield), LT+LB (Resonating Shield) ou B (rolagem).

### Checkpoints

<!-- PROSE:checkpoints -->
| Nível | Teste | Se der errado |
|---|---|---|
| 14–20 | Você acerta o timing do Perfect Strike (~195ms com Window of Opportunity)? **(T)** | Troque Window of Opportunity por **Burgeon I**. No 31 dá pra ir de **Sunder** no RT |
| 41 | Quantos aftershocks do Supercharged Slam acertam o boss, e quanto tempo até o 3º estágio? **(T)** | Se forem só 1–2, o RT vira **Sunder** (gema no lvl 31). A árvore serve igual |
| qualquer | Trocar pro escudo (LB / LT+LB, set 2) e voltar pro RT (set 1) tem atraso perceptível? **(T)** | Bloqueie com antecedência. Se o atraso custar hits, prefira rolar (B) |
| 14+ | Raise Shield tem algo que o Resonating Shield não tem (ex.: stun ao bloquear)? **(T)** | Se tiver, use o LB pra bloqueio rápido e o LT+LB só quando quiser quebrar |
| 22 | Volcanic Fissure (LT+A) limpa melhor que Rolling Slam sozinho? **(T)** | Se não limpar, deixe o LT+A livre. A VF não está no `.build` |
| **~45** | **Você aperta o Infernal Cry a cada 8s no boss? (T)** | **Se não: refazer a rota dos pontos 66–68 (Flare + 2 nós de fogo por Endurance) até o lvl 50.** Sem respec, depois disso não tem volta |
| 40 | Spirit cabe Herald + Manifest Weapon? **(T)** | Testar as duas e ficar com a melhor |

---

## 4. Árvore

<!-- GEN:phases -->
| Fase | Pontos | Notáveis em ordem |
|---|---|---|
| Ato 1 (lvl ~12) | 15 | Brutal → Sturdy Metal → Relentless |
| Ato 2 (lvl ~28) | 35 | Price of Freedom → Burning Strikes → Singular Purpose → Polished Iron → Smash |
| Ato 3 (lvl ~44) | 55 | Skullcrusher → Made to Last → Crushing Verdict → Overheating Blow |
| Ato 4 (lvl ~52) | 67 | Split the Earth → Hard to Kill |
| Atos 5-6 (lvl ~63) | 84 | Flare → Heavy Armour → Overwhelm → The Molten One's Gift |
| Pós-campanha (lvl ~80) | 103 | Prism Guard → Perfect Opportunity → Blade Catcher → In the Thick of It → Blazing Arms |
| Final (lvl ~96) | 119 | Presence Present → Unexpected Finesse → Cruel Methods |
<!-- /GEN -->

### Somas da árvore por fase

Soma acumulada dos maiores modificadores que o classificador entende, sem item nem ascendancy. Condições aparecem entre colchetes; o efeito real depende de uptime (I).

<!-- GEN:sums -->
| Modificador (F, só árvore) | Ato 1 | Ato 2 | Ato 3 | Ato 4 | Atos 5-6 | Pós-campanha | Final |
|---|---|---|---|---|---|---|---|
| inc armour | 45% | 115% | 160% | 160% | 196% | 226% | 271% |
| inc armour_break | 0% | 0% | 0% | 0% | 40% | 40% | 90% |
| flat attr_any | 20 | 40 | 70 | 100 | 100 | 120 | 135 |
| chance cause_an_aftershock [se slam skills] | 0% | 0% | 8% | 16% | 21% | 21% | 21% |
| convert convert_skill_mana_costs | 12% | 36% | 36% | 36% | 36% | 36% | 36% |
| inc damage [attack] | 0% | 0% | 86% | 86% | 86% | 118% | 164% |
| inc damage [se two handed weapons] | 0% | 80% | 80% | 80% | 155% | 155% | 155% |
| inc damage [melee] | 36% | 66% | 66% | 66% | 76% | 76% | 76% |
| inc damage [attack] [se you have an ally in your presence] | 0% | 0% | 0% | 0% | 0% | 0% | 67% |
| inc damage [physical] | 0% | 0% | 0% | 0% | 0% | 0% | 33% |
| inc damage [fire] | 0% | 0% | 0% | 0% | 0% | 32% | 32% |
| regen_pct regen_pct_life | 0.5% | 0.5% | 0.5% | 1.45% | 1.45% | 1.45% | 1.45% |
| flat str | 20 | 20 | 20 | 20 | 20 | 35 | 35 |
| inc stun_buildup | 40% | 60% | 100% | 100% | 137% | 197% | 197% |
<!-- /GEN -->

<!-- PROSE:tree -->
A rota foi otimizada em script pelo **produto dano × sobrevivência** (5 pesos de defesa testados; esta é a de equilíbrio). Os nós que só funcionam com Totem foram excluídos. **(I)**

**Pontos-chave da ordem:** Price of Freedom no ponto 17 (18% do custo de mana vira vida), Skullcrusher no 43, Made to Last no 46, Flare no 68, Heavy Armour no 70, Prism Guard no 89. Nós de aliado só a partir do ponto 108, bem depois do Living Weapon.

**Aftershock (I):** o PoB **não calcula aftershock**. Os textos dos nós estão nos dados, mas sem efeito modelado. No otimizador, o aftershock entrou com metade do valor de um golpe extra, pra ser conservador.

---

## 5. Atributos

<!-- GEN:attributes -->
Escolhas de atributo: 27× +5 Str.

Formato: atributo da árvore (classe + nós + escolhas) / maior requisito das gemas ativas na fase (F, fórmula do PoB). Requisito de item não entra. ⚠ = falta.

| Fase | Str | Dex | Int |
|---|---|---|---|
| Ato 1 (lvl ~12) | 55 / 21 | 7 / 0 | 7 / 0 |
| Ato 2 (lvl ~28) | 75 / 48 | 7 / 0 | 7 / 0 |
| Ato 3 (lvl ~44) | 105 / 74 | 7 / 0 | 7 / 0 |
| Ato 4 (lvl ~52) | 135 / 92 | 7 / 0 | 7 / 0 |
| Atos 5-6 (lvl ~63) | 135 / 102 | 7 / 0 | 7 / 0 |
| Pós-campanha (lvl ~80) | 170 / 136 | 7 / 0 | 7 / 0 |
| Final (lvl ~96) | 185 / 157 | 7 / 0 | 7 / 0 |
<!-- /GEN -->

---

## 6. Defesa

<!-- PROSE:defense -->
**Modelo (I):** body Normal de Str; outros slots ≈ 1× a body. Masterwork: +400 de armour até o 4º trial, +800 depois. Hit = tabela do PoB × 1,5 (×4 pra boss). **Heavy Armour** = 150% da Str exigida por bota + luva + elmo (melhor base de Str do nível).

| lvl | Armour (espada → Cinder Anvil) | Físico tomado, mob | Físico tomado, boss | Spell elemental tomado | Armour fixa do Heavy Armour | Tipo |
|---|---|---|---|---|---|---|
| 44 | ~2.670 → **~3.229** | 0.37 → **0.33** | 0.70 → **0.66** | — | 0 | **I** |
| 62 | ~3.277 → **~5.591** | 0.47 → **0.34** | 0.78 → **0.68** | — | 364 | **I** |
| 83 | ~6.198 → **~8.411** | 0.47 → **0.39** | 0.78 → **0.72** | **0.45** | 486 | **I** |

Somam-se a isso **(F)**:
- **Regen:** 3%/s (Leather Bindings) + 1.45%/s (árvore) + 2,5%/s cercado (In the Thick of It).
- **Vida:** +15% (Kitavan Engraving).
- **Recoup:** 5% do físico evitado volta como vida (Made to Last).
- **Crítico:** armour em dobro contra crítico (Blade Catcher).
- **Resistências:** fogo 75%+ pelo Tantalum; frio/raio ~41% pelo Coal Stoker. **(I)**

**Ponto fraco:** caos. Não tem nada na árvore, então precisa vir do gear.

---

## 7. Mana e Spirit

<!-- PROSE:resources -->
**Modelo (I):** mana = 30 + 4 × lvl + 14; regen 4%/s; Price of Freedom a partir do lvl 14; multiplicadores de mana dos suportes do plano e Efficiency; leech contra monstro do mesmo nível.

| lvl | Mana | Regen | Boneshatter | Rolling Slam | Boss (RT) | Infernal Cry | Leap Slam | HotG | Leech efetivo |
|---|---|---|---|---|---|---|---|---|---|
| 14 | 100 | 4.0/s | 15.4 | 18.8 | 6.3/s | 21.4 | — | — | 8.0% (I) |
| 30 | 164 | 6.6/s | 21.6 | 25.9 | 8.8/s | 27.8 | 29.1 | — | 8.0% (I) |
| 52 | 252 | 10.1/s | 34.9 | 29.6 | 18.5/s | 39.9 | 46.2 | 38.6 | 2.95% (I) |
| 62 | 292 | 11.7/s | 38.0 | 32.4 | 20.2/s | 42.8 | 50.5 | 41.4 | 1.95% (I) |
| 83 | 376 | 15.0/s | 53.4 | 45.0 | 28.1/s | 54.2 | 71.0 | 58.4 | 0.51% (I) |

- **Resonating Shield (LT+LB):** ~12 de mana/s na gema 5 e ~26/s na gema 13, mais que a regen. Use em bloqueios curtos. **(I)**
- **Boss: a mana não fecha.** O RT canalizando gasta mais que a regen (lvl 62: ~20/s contra ~12/s). **Mana flask é obrigatório.** **(I)**
- Se ainda faltar mana no boss: Lifetap no Supercharged Slam, no lugar do Heft. O custo vira vida, e o Smith regenera bem. **(T)**
- **Spirit:** 30 no ato 1, 60 no ato 3, 100 no ato 5. O Herald of Ash custa 30 **(F)**; o custo da Manifest Weapon não está no PoB **(T)**.

---

## 8. Equipamento

<!-- GEN:gear -->
- **Weapon1:** **Set 1: martelo 2H** de maior dano bruto do nível (o Supercharged Slam ignora velocidade). Ex.: Blacksmith Maul (48), Totemic Greatclub (50, warcry empodera +1), Giant Maul (61), Massive Greathammer (77).
- **Weapon2:** **Set 2: qualquer martelo 1H.** Só ocupa a mão; o set 2 existe pro escudo. Nenhuma skill usa essa arma.
- **Offhand2:** **Set 2: escudo de Strength (Armoured Shield)** para Raise Shield [LB] e Resonating Shield [LT+LB]. A armour do escudo soma dano físico ao Resonating Shield.
- **BodyArmour1:** **Body Normal (branca)** de Strength: exigência do Smith's Masterwork. Qualidade e runas valem.
- **Helm1:** **Elmo de Strength**: a Str exigida vira armour pelo Heavy Armour.
- **Gloves1:** **Luvas de Strength**: Heavy Armour.
- **Boots1:** **Botas de Strength**: Heavy Armour.
- **Flask1:** **Mana flask**: obrigatório no boss (Supercharged Slam canalizando gasta mais que a regen).
<!-- /GEN -->

<!-- PROSE:gear -->
- **Afixos:** vida > resistência ao caos > resistências > mana regen.
- O Supercharged Slam ignora velocidade de ataque, então no martelo 2H o que conta é dano bruto. **(F)**

---

## 9. Riscos e o que testar

<!-- PROSE:risks -->
| Item | Tipo | O que fazer |
|---|---|---|
| Aftershocks do Supercharged Slam no boss | **T** | Checkpoint do lvl 41; plano B: Sunder |
| Valor real dos nós de aftershock (Split the Earth e cia.) | **I** | Não modelado pelo PoB |
| Timing do Perfect Strike com Window of Opportunity | **T** | Plano B: Burgeon I / Sunder |
| Atraso na troca de set (escudo no set 2, RT no set 1) | **T** | Bloquear com antecedência ou rolar |
| Manifest Weapon: copia o 2H ou o 1H com o set 2 ativo? | **T** | — |
| O Infernal Cry consome Endurance sempre ou só pra pular o cooldown? | **T** | Afeta quanto tempo o Flare fica ativo |
| Você vai usar o Infernal Cry no boss? (no ato 1, usou 1 vez) | **T** | Checkpoint do lvl ~45; afeta 3 pontos da árvore |
| Custo de Spirit da Manifest Weapon | **T** | Não está no PoB. Decide se o Herald fica depois do 40 |
| Quanta Glory o Hammer of the Gods pede, e quanto 1 Heavy Stun em boss dá | **T** | — |
| Presence Present e os nós de aliado contam a Manifest Weapon? | **T** | Entram só no lvl ~85+ |
| Níveis dos trials | **T** | O `.build` usa 25 / 40 / 55 / 68 |

---

## 10. Opcionais (fora do `.build`)

<!-- PROSE:optional -->
| O quê | Quando |
|---|---|
| **Sunder** (gema no lvl 31) | Plano B do RT de boss |
| **Volcanic Fissure** (lvl 22, LT+A) | Teste no 22. Suportes: Upheaval (livre) + Magnified Area I, Fire Mastery e Elemental Armament I, que hoje estão no Molten Blast. Do 31 em diante o limite de 10 gemas já está cheio: a VF só entra no lugar de outra |
| **Molten Forge** / **Earthquake** | Saíram depois do ato 1: a bigorna ficava esquecida e o Earthquake é lento |
| **Shield Charge** | Se quiser uma fuga com block; tire o Leap Slam |
| **War Banner / Attrition** | Se sobrar Spirit depois da Manifest Weapon e do Herald |
| **Behemoth, Clawed Hammer, Impact Force** | Mais aftershock. Só valem se o aftershock se mostrar forte, e sem respec não entram |
| **Unbreakable** | Mais armour e metade da quebra de armour que você toma; custaria ~2% de dano (I) |

---

## 11. Arquivos `.build`

<!-- GEN:files -->
- **`Cinder Anvil - Completo.build`:** a árvore inteira visível desde o nível 1.
- **`Cinder Anvil - Por Nivel.build`:** cada nó aparece no nível em que você ganha o ponto.

Conteúdo: 119 passivas em ordem (com nível, fase e escolha de atributo no comentário), 0 nós de weapon set, ascendancy `Warrior3`, 12 skills com 40 suportes e 8 notas de equipamento.

- `Cinder Anvil - Completo.build`: validado pelo gerador — 0 erro(s), 0 aviso(s) (JSON, IDs, conexão em ordem, pontos por nível, ascendancy, gemas e suportes, Spirit).
- `Cinder Anvil - Por Nivel.build`: validado pelo gerador — 0 erro(s), 0 aviso(s) (JSON, IDs, conexão em ordem, pontos por nível, ascendancy, gemas e suportes, Spirit).

**Não validado:** o carregamento no jogo.
<!-- /GEN -->

---

## Apêndice — rota nó a nó (119 pontos)

<!-- GEN:appendix -->
**Ato 1**

| # | lvl | Nó | Efeito |
|---|---|---|---|
| 1 | 2 | Melee Damage | 10% increased Melee Damage |
| 2 | 3 | Melee Damage | 10% increased Melee Damage |
| 3 | 4 | Stun Buildup | 15% increased Stun Buildup |
| 4 | 5 | Stun Buildup | 15% increased Stun Buildup |
| 5 | 6 | **Brutal** | 10% increased Stun Buildup; 16% increased Melee Damage; +10 to Strength |
| 6 | 7 | Armour | 15% increased Armour |
| 7 | 8 | **Sturdy Metal** | 80% increased Armour from Equipped Body Armour |
| 8 | 9 | Armour | 15% increased Armour |
| 9 | 10 | **Relentless** | 15% increased Armour; Regenerate 0.5% of maximum Life per second; +10 to Strength |
| 10 | 10 | Atributo | +5 Str |
| 11 | 10 | Atributo | +5 Str |
| 12 | 11 | Atributo | +5 Str |
| 13 | 12 | Atributo | +5 Str |
| 14 | 12 | Life Costs | 6% of Skill Mana Costs Converted to Life Costs |
| 15 | 12 | Life Costs | 6% of Skill Mana Costs Converted to Life Costs |

**Ato 2**

| # | lvl | Nó | Efeito |
|---|---|---|---|
| 16 | 13 | Life Costs | 6% of Skill Mana Costs Converted to Life Costs |
| 17 | 14 | **Price of Freedom** | 15% increased Cost Efficiency of Attacks; 18% of Skill Mana Costs Converted to Life Costs |
| 18 | 15 | Damage against Burning Enemies | 14% increased Damage with Hits against Burning Enemies |
| 19 | 16 | Damage against Burning Enemies | 14% increased Damage with Hits against Burning Enemies |
| 20 | 17 | **Burning Strikes** | Gain 12% of Physical Damage as Extra Fire Damage |
| 21 | 18 | Atributo | +5 Str |
| 22 | 19 | Two Handed Damage | 10% increased Damage with Two Handed Weapons |
| 23 | 20 | Two Handed Damage | 10% increased Damage with Two Handed Weapons |
| 24 | 21 | Two Handed Damage | 10% increased Damage with Two Handed Weapons |
| 25 | 22 | Two Handed Damage | 10% increased Damage with Two Handed Weapons |
| 26 | 23 | **Singular Purpose** | 5% reduced Attack Speed; 20% increased Stun Buildup; 40% increased Damage with Two Handed Weapons |
| 27 | 24 | Atributo | +5 Str |
| 28 | 25 | Armour | 15% increased Armour |
| 29 | 25 | Armour | 15% increased Armour |
| 30 | 25 | Armour | 15% increased Armour |
| 31 | 26 | **Polished Iron** | 25% increased Armour; Gain additional Stun Threshold equal to 30% of Item Armour on Equipped Armour Items |
| 32 | 27 | Melee Damage | 10% increased Melee Damage |
| 33 | 28 | **Smash** | 20% increased Melee Damage; 40% increased Melee Damage against Heavy Stunned enemies |
| 34 | 28 | Atributo | +5 Str |
| 35 | 28 | Atributo | +5 Str |

**Ato 3**

| # | lvl | Nó | Efeito |
|---|---|---|---|
| 36 | 29 | Atributo | +5 Str |
| 37 | 30 | Atributo | +5 Str |
| 38 | 31 | Atributo | +5 Str |
| 39 | 32 | Atributo | +5 Str |
| 40 | 33 | Atributo | +5 Str |
| 41 | 34 | Mace Stun Buildup | 18% increased Stun Buildup with Maces |
| 42 | 34 | Mace Stun Buildup | 18% increased Stun Buildup with Maces |
| 43 | 34 | **Skullcrusher** | 20% more Damage against Heavy Stunned Enemies with Maces |
| 44 | 35 | Armour | 15% increased Armour |
| 45 | 36 | Life Regeneration | 10% increased Life Regeneration rate |
| 46 | 37 | **Made to Last** | 30% increased Armour; 5% of Physical Damage prevented Recouped as Life |
| 47 | 38 | Attack Damage | 12% increased Attack Damage |
| 48 | 39 | Attack Damage | 12% increased Attack Damage |
| 49 | 40 | Attack Damage | 12% increased Attack Damage |
| 50 | 41 | **Crushing Verdict** | 5% reduced Attack Speed; 30% increased Stun Buildup; 50% increased Attack Damage |
| 51 | 42 | Atributo | +5 Str |
| 52 | 43 | Fire Penetration | Damage Penetrates 6% Fire Resistance |
| 53 | 44 | Fire Penetration and Stun Buildup | 10% increased Stun Buildup; Damage Penetrates 5% Fire Resistance |
| 54 | 44 | **Overheating Blow** | Gain 25% of Physical Damage as Extra Fire Damage against Heavy Stunned Enemies |
| 55 | 44 | Mace Aftershock Chance | 8% Surpassing chance for Slam Skills you use yourself to cause an Aftershock |

**Ato 4**

| # | lvl | Nó | Efeito |
|---|---|---|---|
| 56 | 45 | Mace Aftershock Chance | 8% Surpassing chance for Slam Skills you use yourself to cause an Aftershock |
| 57 | 46 | **Split the Earth** | 20% Surpassing chance for Mace Slam Skills you use yourself to cause an Aftershock |
| 58 | 47 | Atributo | +5 Str |
| 59 | 48 | Atributo | +5 Str |
| 60 | 49 | Atributo | +5 Str |
| 61 | 50 | Atributo | +5 Str |
| 62 | 51 | Atributo | +5 Str |
| 63 | 51 | Atributo | +5 Str |
| 64 | 51 | Life Regeneration | Regenerate 0.2% of maximum Life per second |
| 65 | 51 | **Hard to Kill** | 40% increased Flask Life Recovery rate; Regenerate 0.75% of maximum Life per second |
| 66 | 51 | Fire Damage if Consumed Endurance Charge | 18% increased Fire Damage if you've consumed an Endurance Charge in the past 8 seconds |
| 67 | 52 | Fire Damage if Consumed Endurance Charge | 18% increased Fire Damage if you've consumed an Endurance Charge in the past 8 seconds |

**Atos 5-6**

| # | lvl | Nó | Efeito |
|---|---|---|---|
| 68 | 53 | **Flare** | Gain 15% of Damage as Extra Fire Damage if you've consumed an Endurance Charge in the past 8 seconds |
| 69 | 54 | Armour | 18% increased Armour |
| 70 | 55 | **Heavy Armour** | Gain Armour equal to 150% of total Strength Requirements of Equipped Boots, Gloves and Helmet |
| 71 | 56 | Melee and Stun | 10% increased Stun Buildup; 10% increased Melee Damage |
| 72 | 57 | Mace Aftershock Chance and Stun Buildup | 12% increased Stun Buildup; 5% Surpassing chance for Slam Skills you use yourself to cause an Aftershock |
| 73 | 58 | Mace Aftershock Chance | 8% Surpassing chance for Mace Slam Skills you use yourself to cause an Aftershock |
| 74 | 59 | Two Handed Damage | 10% increased Damage with Two Handed Weapons |
| 75 | 60 | Two Handed Damage | 10% increased Damage with Two Handed Weapons |
| 76 | 61 | Two Handed Damage | 10% increased Damage with Two Handed Weapons |
| 77 | 61 | Two Handed Damage | 10% increased Damage with Two Handed Weapons |
| 78 | 61 | Two Handed Damage | 10% increased Damage with Two Handed Weapons |
| 79 | 62 | **Overwhelm** | 15% increased Stun Buildup; 25% increased Damage with Two Handed Weapons |
| 80 | 62 | Armour | 18% increased Armour |
| 81 | 62 | Armour Break | 20% increased Damage against Enemies with Fully Broken Armour |
| 82 | 62 | Armour Break | Break 20% increased Armour |
| 83 | 62 | Armour Break | Break 20% increased Armour |
| 84 | 63 | **The Molten One's Gift** | +10% to Fire Resistance; 15% increased effect of Fully Broken Armour; Fully Broken Armour you inflict also increases Fire Damage Taken from Hits |

**Pós-campanha**

| # | lvl | Nó | Efeito |
|---|---|---|---|
| 85 | 64 | Atributo | +5 Str |
| 86 | 64 | Atributo | +5 Str |
| 87 | 64 | Armour Applies to Fire Damage Hits | +15% of Armour also applies to Fire Damage |
| 88 | 65 | Armour Applies to Fire Damage Hits | +15% of Armour also applies to Fire Damage |
| 89 | 66 | **Prism Guard** | +30% of Armour also applies to Elemental Damage |
| 90 | 67 | Atributo | +5 Str |
| 91 | 68 | Stun Buildup | 15% increased Stun Buildup |
| 92 | 69 | Stun Buildup | 15% increased Stun Buildup |
| 93 | 70 | **Perfect Opportunity** | 30% increased Stun Buildup; Damage with Hits is Lucky against Heavy Stunned Enemies |
| 94 | 71 | Armour | 15% increased Armour |
| 95 | 72 | Armour | 15% increased Armour |
| 96 | 73 | **Blade Catcher** | Defend with 200% of Armour against Critical Hits; +15 to Strength |
| 97 | 74 | Atributo | +5 Str |
| 98 | 75 | Evasion while Surrounded | 30% increased Evasion Rating while Surrounded |
| 99 | 76 | Evasion while Surrounded | 30% increased Evasion Rating while Surrounded |
| 100 | 77 | **In the Thick of It** | Regenerate 2.5% of maximum Life per second while Surrounded |
| 101 | 78 | Fire Damage and Attack Damage | 8% increased Fire Damage; 8% increased Attack Damage |
| 102 | 79 | Fire Damage and Attack Damage | 8% increased Fire Damage; 8% increased Attack Damage |
| 103 | 80 | **Blazing Arms** | 16% increased Fire Damage; 30% increased Flammability Magnitude; 16% increased Attack Damage |

**Final**

| # | lvl | Nó | Efeito |
|---|---|---|---|
| 104 | 81 | Atributo | +5 Str |
| 105 | 82 | Atributo | +5 Str |
| 106 | 83 | Atributo | +5 Str |
| 107 | 84 | Attack Damage | 10% increased Attack Damage |
| 108 | 85 | Attack Damage with nearby Ally | 16% increased Attack Damage while you have an Ally in your Presence |
| 109 | 86 | Attack Damage with nearby Ally | 16% increased Attack Damage while you have an Ally in your Presence |
| 110 | 87 | **Presence Present** | Allies in your Presence have +100 to Accuracy Rating; 35% increased Attack Damage while you have an Ally in your Presence |
| 111 | 88 | Attack Damage and Accuracy | 8% increased Attack Damage; 5% increased Accuracy Rating |
| 112 | 89 | Attack Damage and Accuracy | 8% increased Attack Damage; 5% increased Accuracy Rating |
| 113 | 90 | **Unexpected Finesse** | 20% increased Attack Damage; 30% increased Accuracy Rating while moving |
| 114 | 91 | Armour | 15% increased Armour |
| 115 | 92 | Armour | 15% increased Armour |
| 116 | 93 | Armour | 15% increased Armour |
| 117 | 94 | Armour Break and Physical Damage | Break 10% increased Armour; 6% increased Physical Damage |
| 118 | 95 | Physical Damage | 12% increased Physical Damage |
| 119 | 96 | **Cruel Methods** | Break 40% increased Armour; 15% increased Physical Damage |

<!-- /GEN -->
