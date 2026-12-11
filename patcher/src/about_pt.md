# Painel lateral da página em português (patcher/make.py lê as seções abaixo; "## chave: Título" = título, "- " = item)
# Mantenha em sintonia com README.md (XvSF) e patcher/src/mshvsf.md (MSHvSF, MvC, introdução).

## intro: Quais jogos
- **X-Men vs. Street Fighter** (EUA, SLUS-00627): tag hack 1.5.
- **Marvel Super Heroes vs. Street Fighter** (EUA, SLUS-00793): tag hack 1.2.
- **Marvel vs. Capcom** (EUA, SLUS-01059): tag hack 1.1.
- A página reconhece o jogo pelos arquivos do seu disco e confere o dump exato pelo SHA-1. Outros lançamentos (Japão, Europa), imagens que já estão com patch e dumps alterados são recusados, com o motivo.

## xvsf: O que isto faz
- Os quatro personagens da luta são carregados por completo (o jogo original só carrega um parceiro cortado), sem acesso ao disco durante a luta.
- Troque de personagem a qualquer momento com **HP + HK**. O parceiro entra com um ataque e vira o personagem controlado, com todos os golpes.
- Cada personagem tem a sua barra de vida; as duas aparecem para cada lado.
- Um personagem nocauteado é substituído pelo parceiro. A luta tem um round só e termina quando os dois personagens de um time caem.
- Só o personagem que está no banco recupera vida.
- A CPU troca de personagem sozinha, com a lógica original do arcade.
- Dá para trocar de personagem contra o chefe final.
- Team super e counter assist precisam de um parceiro ainda de pé.
- A música muda para o tema de quem entra depois de um nocaute.
- A dificuldade da CPU sobe durante a primeira luta como no arcade (a versão de PlayStation começava no máximo), e o cronômetro do round usa a velocidade do arcade.
- O carregamento das lutas é mais rápido que no disco original: uma luta de VERSUS carrega em uns 12,9 s em vez de 17,9 s (1.4). O jogo lê cópias comprimidas do cenário, da tela de VS, dos efeitos e do código dos personagens, e lê os primeiros arquivos da luta enquanto a animação de VS roda.
- A decodificação de sprites que antes travava um quadro agora roda no tempo livre antes da atualização da tela, então há menos lentidão.
- START depois de uma luta vencida pula a fala de vitória, a tela de personagens e a tela de VS e carrega a próxima luta (no Arcade). O movimento livre depois do nocaute agora fica no SELECT.
- **TEAM VERSUS** no menu principal (logo abaixo de VERSUS MODE), no lugar do VERSUS CPU. Com um controle ele funciona como o VERSUS CPU: quem escolhe monta os dois times e luta contra a CPU, na dificuldade do OPTION MODE. O **L2** na seleção de personagens abre o TEAM SETUP: quatro lugares, cada um ocupado por um controle ou deixado para a CPU. Até quatro jogadores com um multitap na porta 1, ou dois com dois controles. O controle segue o personagem que está em campo, e o jogador que está esperando entra com R1 + R2.
- **Cores extras do Sega Saturn**: as duas cores extras de cada personagem da versão de Saturn. Na seleção de personagens segure SELECT e confirme com R1 para a primeira, R2 para a segunda.
- **Cenário RANDOM** ("?" na seleção de cenário do VERSUS, um cenário novo a cada luta) e **personagem aleatório** (segure START na seleção de personagens).
- **EX OPTIONS** no menu principal: ARCADE BALANCE (salvo no memory card; OFF mantém as regras do PlayStation exatamente como antes, ON usa as regras do arcade: metade do ganho de barra de super, sem encadear supers e os comandos do arcade para o team super e o Variable Counter), STAGE ANIM FULL / OFF, ACHIEVEMENT POPUP e INFINITE SUPER METER (desligado por padrão; a barra esvazia conforme você usa e depois enche de novo; com ele ligado as conquistas não desbloqueiam). Também: o diálogo do Apocalypse antes da luta (do arcade japonês, com texto em inglês nosso), a fábrica química explode no primeiro nocaute como no arcade, e PERFECT só com o time inteiro sem dano.
- Conquistas embutidas (28): uma página ACHIEVEMENTS no menu principal, avisos de desbloqueio e progresso salvo no memory card. Elas não contam no TEAM VERSUS. No PS2 (também com OPL / POPStarter) ou no PS3 elas se desligam sozinhas e o jogo roda normalmente.
- Telas de abertura curtas antes do jogo começar (START ou X pula o logo) e uma linha de versão no menu principal.

## xvsf: Controles
- Troca de personagem: **HP + HK**.
- Botões padrão: HP = R1, HK = R2, 3P = L1, 3K = L2 (ou seja, a troca é R1 + R2).

## xvsf: Quadros restaurados (opcional, 8 MB)
- Montada com um ROM set do arcade, a imagem também leva quadros de animação que a versão de PlayStation cortou, convertidos dos gráficos do arcade na hora da montagem.
- Restaurados: Wolverine, Cyclops, Storm, Rogue, Gambit, Sabretooth, Juggernaut, Magneto, Dhalsim, Zangief e Cammy (animações do corpo e, onde a versão de PlayStation cortou, capas, rastros de golpes e raios), três sprites cortados do Ryu e a tela de seleção de personagens.
- Não restaurados: Ken, Chun-Li, M. Bison, Akuma, Charlie e Apocalypse usam os quadros da versão de PlayStation. Alguns golpes dos personagens restaurados também mantêm os quadros originais do port.
- Os quadros só são usados num console com 8 MB de RAM (uma opção do emulador, como o "Enable 8MB RAM" do DuckStation, ou um console/core de FPGA preparado para isso). Aí o menu principal mostra "8MB" depois da versão, e o EX OPTIONS ganha a linha ARCADE FRAMES ON / OFF. Num console comum de 2 MB, a mesma imagem roda como o tag hack normal.
- Carregamento mais curto com 8 MB: os personagens ficam na memória entre as lutas, junto com os arquivos das telas de seleção, vitória e VS. Isso economiza uns 3 a 6 segundos entre uma luta e outra. Desde a 1.5 os arquivos que toda luta usa também ficam na memória: uma revanche leva uns 8,0 s, depois 5,4 s, em vez de uns 12,6 s.
- ROM sets do arcade suportados: `xmvsf`, `xmvsfu`, `xmvsfu1d` (com o set pai).

## xvsf: Como cabe em 2 MB
- Quatro personagens completos precisam de uns 2,0 MB; só há uns 1,24 MB livres. Os sprites dos personagens são recodificados com um codec mais compacto e decodificados por uma rotina colocada dentro do jogo, o código dos personagens é realocado na hora do carregamento, e um novo carregador de lutas junta tudo e escolhe, a cada luta, a codificação de sprites mais rápida que ainda cabe.

## mshvsf: O que isto faz
- Os modos Arcade e Versus viram um jogo de tag-team: dois personagens completos de cada lado, com as regras de troca do modo Cross Over do jogo.
- Troque com **HP + HK** (R1 + R2 no padrão). Uma barra de vida por personagem; só quem está no banco recupera vida; um personagem nocauteado é substituído pelo parceiro e o round acaba quando os dois caem.
- Cada personagem da luta usa o seu banco de som completo (parceiros incluídos), reconstruído a partir do seu disco.
- O modo Training também usa as regras de troca, e o HUD mostra o parceiro do boneco de treino. Os personagens secretos são escolhidos segurando SELECT (Apocalypse: SELECT seis vezes no Akuma).
- As lutas do **HERO BATTLE** também são lutas de tag (um round, troca, team supers, a CPU troca); o resto do modo não muda. A terceira linha dele, **NORIMARO**, está no disco americano mas nunca podia ser escolhida; agora pode.
- START depois de uma luta vencida pula a fala de vitória e o mapa.
- **TEAM VERSUS** no menu principal (logo abaixo de VERSUS), no lugar do VERSUS CPU. Com um controle ele funciona como o VERSUS CPU: quem escolhe monta os dois times e luta contra a CPU. O **L2** na seleção de personagens abre o TEAM SETUP: quatro lugares, cada um ocupado por um controle ou deixado para a CPU. Até quatro jogadores com um multitap na porta 1, ou dois com dois controles. O controle segue o personagem que está em campo, e o jogador que está esperando entra com R1 + R2. START no aviso de SHORT CUT depois da luta dá uma revanche com os mesmos times.
- **EX super cancels**: com ARCADE BALANCE OFF (o padrão) as lutas de tag encadeiam um super em outro super diferente, como o VERSUS do próprio jogo de PlayStation fazia.
- **Cenário RANDOM** ("?" na seleção de cenário do VERSUS, um cenário novo a cada luta) e **personagem aleatório** (segure START na seleção de personagens).
- **EX OPTIONS** no menu principal: STAGE ANIM, ACHIEVEMENT POPUP, ARCADE BALANCE (as regras do arcade de barra e defesa, desligado por padrão; ligado também tira o dano extra que o Cyber-Akuma toma no PlayStation) e INFINITE SUPER METER (desligado por padrão; a barra esvazia conforme você usa e depois enche de novo; com ele ligado as conquistas não desbloqueiam).
- **Norimaro** pode ser escolhido, com um texto de final em inglês feito por nós, e tem o hyper Ultra Variety Private Memories e o balão "AUTOGRAPH PLEASE!" da provocação como no jogo japonês.
- Mech-Zangief, Shadow e Dark Sakura mostram as cenas de final do jogo japonês, com texto em inglês feito por nós.
- Carregamento mais rápido: uma luta de VERSUS carrega em uns 14,4 s em vez de 17,0 s, uma revanche em 13,5 s em vez de 16,1 s.
- A maioria dos sprites dos personagens usa um codec novo (DSM2), que decodifica mais rápido.
- A opção CROSS OVER do menu principal some (este modo substitui ela); a linha de versão no menu principal mostra a versão. Telas de abertura: o logo da pepasoft (START ou X pula) e depois um aviso de que este é um patch gratuito feito por fãs.

## mshvsf: Conquistas
- Embutidas: 53 conquistas adaptadas do set do RetroAchievements feito por Lowsun, sete delas para o HERO BATTLE. Uma página ACHIEVEMENTS no menu principal, avisos de desbloqueio e progresso salvo no memory card. As conquistas que já estão no seu cartão continuam lá.
- As conquistas não contam no TEAM VERSUS.
- No PS2 (também com OPL / POPStarter) ou no PS3 elas se desligam sozinhas e o jogo roda normalmente.

## mshvsf: Quadros restaurados (opcional, 8 MB)
- Com um ROM set do arcade, a imagem também leva quadros de animação que a versão de PlayStation cortou, reconstruídos dos sprites do arcade na hora da montagem.
- A imagem de 8 MB tem tudo da 1.2. As vozes vêm da memória extra, e cerca de dois terços delas são as gravações do arcade (12 kHz em vez de 3 a 9 kHz, com a duração completa), convertidas na montagem a partir do ROM set. Cada animação restaurada é conferida com os dados do arcade (restaurada inteira ou não).
- Depois de um nocaute com um hyper combo o locutor fala de novo o nome do hyper (só no 8 MB: a imagem de 2 MB não tem memória de som sobrando para isso).
- Carregamento mais rápido com 8 MB: a primeira luta em uns 19,6 s em vez de 24,5 s, uma revanche em 5,8 s em vez de 8,3 s.
- Eles só são usados quando o console tem 8 MB de RAM (DuckStation / SwanStation: Settings → Console → Enable 8MB RAM). Aí o menu principal mostra “8MB”. Num console de 2 MB, a mesma imagem roda como o tag hack normal.

## mshvsf: Compatibilidade
- Testado num PlayStation de verdade (PSIO), no MiSTer (2 MB e 8 MB), no PSP / PS Vita (Adrenaline) e em emuladores. PS3 (testado): roda, e as conquistas se desligam sozinhas.
- PS2 com OPL / POPStarter (testado): o travamento na introdução da luta foi corrigido na 1.2. As conquistas se desligam, e o EX OPTIONS esconde INFINITE SUPER METER e ACHIEVEMENT POPUP.

## mvc: O que isto faz
- Toda luta de Arcade e Versus vira uma luta de tag 2 contra 2 de verdade, com quatro personagens diferentes e completos mais um parceiro especial (assist), num PlayStation comum de 2 MB.
- Troque com **HP + HK** (R1 + R2 no padrão). Uma barra de vida por personagem, a vida vermelha se recupera no banco, um personagem nocauteado é substituído pelo parceiro. A CPU troca mais ou menos na frequência do arcade.
- **Parceiros especiais (assists)** em toda luta de tag: EX OPTIONS ASSISTS ROULETTE (a roleta do arcade), NORMAL (escolha na grade, oferecida antes de cada luta do ARCADE) ou OFF. Shadow e Sentinel são escolhidos apertando BAIXO no Iceman e no Colossus. TRAINING: assists ilimitados, como no jogo original.
- **Onslaught é jogável** no Versus e no Arcade, com o próprio final.
- **Variable Cross** (Duo Team Attack): o seu parceiro de tag de verdade entra no ataque. Ele toca o próprio tema e depois o tema do parceiro que entra; uma luta sempre termina com o tema do vencedor.
- Cada parceiro e cada assist usa o seu próprio banco de som.
- **TEAM VERSUS** no menu principal (logo abaixo de VERSUS), no lugar do VERSUS CPU. Com um controle ele funciona como o VERSUS CPU: quem escolhe monta os dois times e luta contra a CPU. O **L2** na seleção de personagens abre o TEAM SETUP: quatro lugares, cada um ocupado por um controle ou deixado para a CPU. Até quatro jogadores com um multitap na porta 1, ou dois com dois controles. O controle segue o personagem que está em campo, e o jogador que está esperando entra com R1 + R2.
- **Cenário RANDOM** na seleção de cenário do VERSUS e **personagem aleatório** (segure START na seleção de personagens).
- **EX OPTIONS** no menu principal, salvo junto com o save do próprio jogo no memory card: STAGE ANIM, INTRO, ACHIEVEMENT POPUP, ASSISTS, ARCADE BALANCE (desligado por padrão; ligado: o ganho de barra do arcade ao defender, o mínimo de vida vermelha e as barras de vida amarelas do arcade; desligado: os cancelamentos de hyper em hyper do PlayStation) e INFINITE SUPER METER (desligado por padrão; a barra esvazia conforme você usa e depois enche de novo; com ele ligado as conquistas não desbloqueiam).
- Carregamento mais rápido: cada personagem é uma leitura só do disco, uns 17,2 s por carregamento de VERSUS em vez de 21,1 s.
- Corrigido na 1.1: o travamento do War Destroyer do War Machine, a primeira forma do Onslaught travando depois do nocaute com SHORT CUT, um Onslaught da CPU nocauteado fora do próprio cenário tremendo para sempre, a seleção de cenário presa com um Onslaught jogável.
- Telas de abertura: o logo da pepasoft (START ou X pula) e depois um aviso de que este é um patch gratuito feito por fãs. O menu principal mostra a linha de versão.

## mvc: 8 MB (opcional)
- Dê para a página o seu próprio ROM set do arcade (`mvsc`) e a imagem também leva o loader de 8 MB. Num console com 8 MB de RAM ele acrescenta quadros de animação do arcade (conferidos com os dados do arcade, animação por animação), efeitos e intros dos personagens em resolução total, e vozes do arcade tocadas da memória extra com qualidade total.
- Carregamento mais rápido com 8 MB: a primeira luta de VERSUS em uns 13,0 s em vez de 28,5 s, uma revanche em 6,1 s em vez de 13,3 s.
- 8 MB de RAM: DuckStation / SwanStation: Settings → Console → Enable 8MB RAM, ou a opção de 8 MB de RAM do core PSX do MiSTer. Aí o menu principal mostra “8MB”, e o EX OPTIONS troca a linha INTRO por ARCADE FRAMES ON / OFF. Num console de 2 MB, a mesma imagem roda exatamente como a imagem de 2 MB.

## mvc: Conquistas
- Embutidas: 75 conquistas adaptadas do set do RetroAchievements feito por SherryBirkin, uma página ACHIEVEMENTS no menu principal, avisos de desbloqueio e progresso num arquivo próprio no memory card.
- As conquistas não contam no TEAM VERSUS. No PS2 (também com OPL / POPStarter) ou no PS3 elas se desligam sozinhas.

## mvc: Compatibilidade
- Testado num PlayStation de verdade (PSIO), no MiSTer e em emuladores (Beetle PSX, SwanStation 2 MB e 8 MB).
- PS2 / PS3: o TEAM VERSUS aparece no menu principal; na BIOS do PS2 / PS3 os assists ficam desligados e o EX OPTIONS esconde ASSISTS. PS2 com OPL / POPStarter (testado): o travamento na introdução da luta foi corrigido na 1.1; o EX OPTIONS esconde INFINITE SUPER METER e ACHIEVEMENT POPUP e mantém ASSISTS.

## legal: Aviso legal
- Este é um projeto de fã não oficial, sem ligação nem aprovação da editora do jogo ou dos donos dos direitos. Todo o conteúdo do jogo continua sendo propriedade dos seus donos. Use só com um disco que seja seu.
