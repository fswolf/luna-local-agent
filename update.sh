#!/usr/bin/env bash
# Update Luna to the latest version from GitHub:   ./update.sh
#
#   1. copies config.json and portrait/nightstand.json to agent/backups/ first,
#      so your settings are safe (both are yours and not in git; config.example.json
#      and portrait/nightstand.example.json are the defaults)
#   2. pulls the update, keeping any changes you made (git's autostash)
#   3. installs any Python packages the update added
#   4. checks her servers and says plainly what's missing, if anything
cd "$(dirname "$(realpath "$0" 2>/dev/null || echo "$0")")" || exit 1

if [ ! -d .git ]; then
    echo "This folder isn't a git clone, so there's nothing to pull. Clone it again with:"
    echo "  git clone https://github.com/fswolf/luna-local-agent.git ~/luna-ai"
    exit 1
fi

# Your own files, never in git, and where each is kept over the pull.
stamp=$(date +%Y%m%d-%H%M%S)
yours=(config.json portrait/nightstand.json)
declare -A backup=([config.json]="agent/backups/config-$stamp.json"
                   [portrait/nightstand.json]="agent/backups/nightstand-$stamp.json")
for file in "${yours[@]}"; do
    if [ -f "$file" ]; then
        mkdir -p agent/backups
        cp "$file" "${backup[$file]}" && echo "Saved your $file as ${backup[$file]}"
    fi
done

before=$(git rev-parse HEAD)
if ! git pull --autostash; then
    echo
    echo "The update didn't go through. 'git status' shows what's in the way."
    for file in "${yours[@]}"; do
        [ -f "${backup[$file]}" ] && echo "Your $file is safe in ${backup[$file]}."
    done
    exit 1
fi

# Your changes and the update's in the same file: git leaves that file
# marked as conflicted. config.json and portrait/nightstand.json are yours,
# so they go back to your copy (anything new the update added is filled in
# at the next start: core/config_file.py).
conflicted=$(git diff --name-only --diff-filter=U)
if [ -n "$conflicted" ]; then
    for file in "${yours[@]}"; do
        if echo "$conflicted" | grep -qxF "$file" && [ -f "${backup[$file]}" ]; then
            # the update's copy if it still has one; if it took the file out
            # of git, just let go of the old tracked copy
            git checkout -q HEAD -- "$file" 2>/dev/null || git rm -q --cached "$file" 2>/dev/null
            mkdir -p "$(dirname "$file")"
            cp "${backup[$file]}" "$file"
            echo "$file: kept your settings."
        fi
    done
    conflicted=$(git diff --name-only --diff-filter=U)
    if [ -n "$conflicted" ]; then
        echo
        echo "These files have both your changes and the update's in them:"
        echo "$conflicted" | sed 's/^/  /'
        echo "To take the update's version of one:   git checkout HEAD -- <file>"
        echo "Your own version is kept in the stash:  git stash list"
        exit 1
    fi
    git reset -q                    # your other changes stay as they were, just unstaged
    git stash drop -q 2>/dev/null   # settled: the autostash isn't needed any more
fi

# config.json and portrait/nightstand.json used to be in git. The update
# that took one out removes the old tracked copy, so yours comes back from
# the backup made above.
for file in "${yours[@]}"; do
    if [ ! -f "$file" ] && [ -f "${backup[$file]}" ]; then
        mkdir -p "$(dirname "$file")"
        cp "${backup[$file]}" "$file" && echo "$file: kept your settings (it's yours now, outside git)."
    fi
done

if [ "$before" = "$(git rev-parse HEAD)" ]; then
    echo "Already up to date."
else
    echo
    echo "What's new:"
    git --no-pager log --oneline --no-decorate "$before"..HEAD | head -20
fi
echo
exec ./start.sh --update
