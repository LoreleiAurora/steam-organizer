#!/bin/sh
# Validates Conventional Commit messages, one per line, on stdin.
# Single source of truth for the format; used by the commit-msg hook
# in .githooks and by the commits job in ci.yml.

types='feat|fix|chore|docs|refactor|test|style|ci|build|perf|revert'
pattern="^($types)(\\([a-z0-9-]+\\))?!?: .+"

status=0
while IFS= read -r line; do
    [ -z "$line" ] && continue
    case $line in
        # Merge commits carry the branch name, not a message.
        "Merge "*) continue ;;
        # git revert's auto-generated subject quotes the old one.
        'Revert "'*) continue ;;
    esac
    if ! printf '%s\n' "$line" | grep -Eq "$pattern"; then
        echo "Invalid commit message: $line"
        status=1
    fi
done

if [ $status -ne 0 ]; then
    echo ""
    echo "Expected: <type>(<scope>)?: <subject>"
    echo "Types:    feat, fix, chore, docs, refactor, test, style, ci, build, perf, revert"
    echo 'Examples: feat(sync): keep compatdata links fresh'
    echo '          fix(watcher): survive inotifywait hiccups'
    echo '          chore: bump ruff'
fi
exit $status
