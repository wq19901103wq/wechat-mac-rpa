# Contributing to wechat-mac-rpa

First off, thanks for taking the time to contribute! 🎉

See the [documentation index](docs/INDEX.md#maintenance) for the project workflow and maintenance guides.

## Ways to Contribute

- 🐛 **Report bugs** — Open an issue with a clear description and steps to reproduce
- 💡 **Suggest features** — Share your ideas in Discussions or Issues
- 📝 **Improve documentation** — Fix typos, add examples, translate docs
- 🔧 **Submit code** — Fix bugs, add features, improve performance
- ⭐ **Star the repo** — Help others discover the project

## Getting Started

1. **Fork** the repository
2. **Clone** your fork: `git clone --recurse-submodules https://github.com/<your-username>/wechat-mac-rpa.git`
3. **Create a branch**: `git checkout -b feature/your-feature-name`
4. **Make your changes**
5. **Commit** with a clear, descriptive message
6. **Push** and open a Pull Request

## Development Setup

Use Python 3.10 on macOS to match CI. Run these commands from a fresh checkout. The public tests use synthetic inputs and run without API credentials. Tests that require local reports skip when those files are missing.

```sh
git submodule update --init --recursive
python3.10 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m pytest src/tests \
  --ignore=src/tests/test_perception_recovery.py \
  --ignore=src/tests/test_unread_badge.py
```

This matches [required CI](.github/workflows/ci.yml). [Quality](.github/workflows/quality.yml) runs all public tests, including the two reader suites. To check them separately, run `.venv/bin/python -m pytest src/tests/test_perception_recovery.py src/tests/test_unread_badge.py`. The pinned reader has known differences in unread detection, merging and recovery after cloud errors. The bot's own [perception adapter](src/perception/bot_pipeline.py) suppresses stale results on cloud failures.

Review your staged changes and run `.venv/bin/python scripts/check_privacy.py --staged` before committing. Use the [setup guide](README_EN.md#quick-start) for real WeChat access.

## Code Style

- Follow existing code patterns in the codebase
- Add type annotations for all public functions
- Keep functions focused — single responsibility
- Add docstrings for complex logic

## Where to make changes

This repository handles WeChat automation, local message storage, calls to Digital Human and delivery confirmation. Use synthetic data for public tests. Keep personal chat examples, prompts and credentials outside Git.

Contribute generation, example retrieval, review and evaluation changes to [Digital Human](https://github.com/wq19901103wq/digital-human). See the [integration guide](docs/03-guides/DIGITAL_HUMAN_DRAFT.md) for the boundary between the two projects. The [archive](docs/archive/README.md#rpa-c0) explains how to retrieve the earlier RPA experiments.

## Pull Request Guidelines

- Keep PRs focused — one feature or fix per PR
- Include a clear description of what changed and why
- If adding a new feature, update relevant documentation
- If your PR addresses an issue, reference it: `Fixes #123`

## Reporting Bugs

When reporting a bug, please include:

- macOS version and WeChat version
- Python version
- Steps to reproduce
- Expected vs actual behavior
- Relevant log output (remove sensitive info)

## Questions?

Feel free to open a Discussion or an Issue. We're happy to help!

---

By participating in this project, you agree to abide by our code of conduct: be respectful, constructive, and helpful.
