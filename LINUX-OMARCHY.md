# Freefall no Omarchy (branch `linux-omarchy`)

Porte mínimo do Freefall para Linux. O cérebro em Python (planner, decisor,
porta de segurança, tarefas, voz) é o do upstream, sem mudança de lógica. A
camada nova fica em `src/freefall/linux/`:

| Parte | macOS (upstream) | Linux (aqui) |
|---|---|---|
| Captura de tela | ScreenCaptureKit | X11: mss · Wayland: grim |
| Mouse e teclado | Quartz CGEvent | X11: XTEST (+ xdotool para texto) · Wayland: ydotool + wtype |
| Esc duas vezes / mão humana pausa | CGEvent tap | X11: XInput2 raw (ignora o XTEST do próprio agente) · Wayland: evdev |
| `open "App"` | app Swift | Chromium com perfil próprio, terminal, pastas, `.desktop` |
| Microfone | AVFoundation | PipeWire (sounddevice) |
| Interface | app de barra de menu | painel tkinter (`python -m freefall.linux.panel`) |
| Acessibilidade (AX, `#N`) | sim | não (age só por pixels) |

## Abrir

    freefall-bancada                     # painel na bancada "freefall" (Super+F1…F5 para ver)
    freefall-bancada run --text "abra o navegador e procure X"          # dry-run, só mostra o plano
    freefall-bancada run --live --text "..."                            # age (pede para digitar live)
    freefall-bancada doctor
    freefall-bancada screenshot /tmp/x.png

No painel: escreva o pedido (ou segure **Falar**), escolha Dry-run ou Live, **Run**.

## Parar

- **Esc duas vezes em 1 s** na bancada, ou o botão **Stop** do painel.
- Mexer no mouse/teclado da bancada pausa o agente no Live.

## Trocar de modelo

Padrão em `~/.config/freefall/config.toml` (fora do repo): 9Router Hostinger,
`cc/claude-opus-5-5(medium)` planeja, `cc/claude-fable-5-2` decide, `cx/transcribe` transcreve.

    freefall-bancada --modelo cc/claude-fable-5-2 run --text "..."   # só desta vez
    FREEFALL_PROVIDER=gemini:gemini-3.1-flash-lite freefall-bancada run ...  # outro provedor (precisa da chave no ambiente)

A chave é lida de `~/.config/rotas/keys/hostinger.key` já dentro da bancada e
passa só pelo ambiente do processo; nunca entra no repo nem na linha de comando.

## Onde roda

Por padrão só dentro da bancada `agent-bench` (X11 próprio). Os workspaces do
Lucas ficam de fora. Para usar na sessão Hyprland dele (decisão dele):

    FREEFALL_ALVO=sessao FREEFALL_SESSAO_OK=1 freefall-bancada

Esse alvo é experimental (grim + ydotool + evdev; precisa de `ydotoold` rodando
e do usuário no grupo `input`) e ainda não foi testado na sessão real.
