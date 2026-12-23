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
2. **Clone** your fork: `git clone https://github.com/<your-username>/wechat-mac-rpa.git`
3. **Create a branch**: `git checkout -b feature/your-feature-name`
4. **Make your changes**
5. **Commit** with a clear, descriptive message
6. **Push** and open a Pull Request

## Development Setup

```bash
# Clone the repo
git clone https://github.com/wq19901103wq/wechat-mac-rpa.git
cd wechat-mac-rpa

# Create virtual environment
python3 -m venv venv
source venv/bin/activate

# Install dependencies
pip install -r requirements-dev.txt

# Copy config template
cp .env.example .env
# Edit .env with your API keys
```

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
