$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$pin = "95ed1800e67793b18fd37b40468cb9eeab8a7588"
$upstream = Join-Path $root ".cache/jagua-rs"
if (-not (Test-Path -LiteralPath $upstream)) {
    git clone --no-checkout https://github.com/JeroenGar/jagua-rs.git $upstream
    if ($LASTEXITCODE) { throw "Cannot obtain jagua-rs" }
    git -C $upstream checkout --detach $pin
    if ($LASTEXITCODE) { throw "Cannot check out the pinned revision" }
}
if ((git -C $upstream rev-parse HEAD) -ne $pin) { throw "Unexpected jagua-rs revision in $upstream" }
if (git -C $upstream status --porcelain --untracked-files=no) { throw "Local edits in jagua-rs" }
$local = Join-Path $root ".cache/cargo/bin/cargo.exe"
if (Test-Path -LiteralPath $local) {
    $env:RUSTUP_HOME = Join-Path $root ".cache/rustup"
    $env:CARGO_HOME = Join-Path $root ".cache/cargo"
    $env:Path = "$env:CARGO_HOME\bin;$env:Path"
}
$env:CARGO_TARGET_DIR = Join-Path $root ".cache/rust-target"
cargo build --locked --release --manifest-path (Join-Path $PSScriptRoot "Cargo.toml")
if ($LASTEXITCODE) { throw "Release build failed" }
