#!/usr/bin/env bash
# Install the pre-commit hook: one line that runs the staged-change secret scan.
set -euo pipefail
hooks="$(git rev-parse --git-path hooks)"
mkdir -p "$hooks"
printf '#!/usr/bin/env bash\nexec make -s secrets-staged\n' > "$hooks/pre-commit"
chmod +x "$hooks/pre-commit"
echo "install_hooks: pre-commit runs make secrets-staged"
