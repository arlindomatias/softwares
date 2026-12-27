# Correção: o Landscape PDF Reader fecha sozinho no Windows

## Problema

Em alguns computadores com Windows, o programa fecha logo após abrir, sem mensagem.

- **Causa:** o programa pode usar Vulkan para desenhar as janelas, e o driver Vulkan de algumas placas Intel quebra.
- **Caso confirmado:** Intel UHD Graphics 620, driver 27.20.100.9664. A falha é `0xc0000005` em `igvk64.dll`.
- **Por que não há mensagem:** a quebra acontece dentro do driver, e o Windows encerra o programa na hora.

| Modo gráfico | Resultado nesse computador |
|---|---|
| Vulkan | Fechou com erro |
| DirectX 12 | Abriu |
| OpenGL | Abriu |

## Solução

No Windows, usar só DirectX 12 e OpenGL. No Linux, nada muda. A variável `WGPU_BACKEND` continua permitindo escolher outro modo.

## 1. Mudar o código

Só um arquivo muda: `landscape-pdf-reader/crates/reader-desktop/src/lib.rs`. Não há dependência nova.

**1.1.** Abaixo de `use eframe::egui::{self, Context, ViewportBuilder};`, adicione:

```rust
use eframe::egui_wgpu::{WgpuConfiguration, WgpuSetup};
use eframe::wgpu::Backends;
```

**1.2.** Logo antes de `/// Files that the reader keeps.`, adicione:

```rust
/// Some Intel drivers for Windows crash in Vulkan, which ends the reader without a
/// message. `WGPU_BACKEND` still chooses any backend.
fn wgpu_options() -> WgpuConfiguration {
    let mut options = WgpuConfiguration::default();
    if cfg!(windows)
        && Backends::from_env().is_none()
        && let WgpuSetup::CreateNew(setup) = &mut options.wgpu_setup
    {
        setup.instance_descriptor.backends = Backends::DX12 | Backends::GL;
    }
    options
}
```

**1.3.** Na função `run`, dentro de `eframe::NativeOptions`, adicione a linha `wgpu_options`:

```rust
            .with_transparent(wayland),
        wgpu_options: wgpu_options(),
        ..Default::default()
```

## 2. Mudar a versão para 0.1.3

Quem já baixou a 0.1.2 continua com o erro. A correção só chega às pessoas em uma versão nova.

1. Em `landscape-pdf-reader/Cargo.toml`, troque `version = "0.1.2"` por `version = "0.1.3"`.
2. Em `landscape-pdf-reader/README.md`, troque `landscape-pdf-reader_0.1.2_amd64.deb` por `landscape-pdf-reader_0.1.3_amd64.deb`.
3. Na pasta `landscape-pdf-reader`, rode os comandos abaixo. O primeiro também atualiza o `Cargo.lock`, que precisa ir no commit: sem ele, o build do GitHub falha por causa do `--locked`.

```bash
cargo check --workspace
cargo fmt --check
cargo clippy --workspace --all-targets
cargo test --workspace
```

## 3. Testar antes de publicar

1. Envie a mudança em uma branch, com o commit `Avoid Vulkan on Windows`.
2. No GitHub, abra **Actions > Build Landscape PDF Reader > Run workflow**. Escolha a branch e deixe a caixa de release **desmarcada**.
3. Baixe `landscape-pdf-reader-windows-x64` na página da execução e extraia tudo.
4. No computador com a Intel UHD 620, abra `Landscape PDF Reader.exe` **diretamente**. O atalho `Abrir Landscape.cmd` força o DirectX 12 e esconderia o erro.
5. Confira:
   - [ ] O programa abre e continua aberto.
   - [ ] Um PDF abre, rola e muda de zoom.
   - [ ] O programa fecha e abre de novo com o mesmo PDF.

O teste automático do GitHub não substitui este: a versão 0.1.2 passou nele e mesmo assim quebrou neste computador.

## 4. Publicar

1. Faça o merge na `main`.
2. Rode o mesmo workflow na `main`, agora com a caixa de release **marcada**. Ele cria a versão `landscape-pdf-reader-v0.1.3` com o `.zip` e o `.deb`.
3. Edite o texto da versão e inclua:

```markdown
**Fixed**

- On Windows, the reader no longer closes at the start on computers with some Intel graphics drivers.
```

## O que já foi verificado

- O código da etapa 1 compila no Linux, sem avisos do `clippy` no `reader-desktop`.
- O DirectX 12 e o OpenGL abriram o programa 0.1.2 no computador afetado.
- **Falta:** compilar para Windows com a mudança e abrir o novo `.exe` nesse computador (etapa 3).
