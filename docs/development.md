# Local Development Setup - Nepal Compliance

Developer's guide to setup Nepal Compliance locally on Frappe v15 and run tests.

Versions:
```
  Python 3.14       (newest Frappe v15 accepts: >=3.11,<3.15)
  Node 26 LTS
  MariaDB 12.3 LTS
  Redis 8
  Frappe, ERPNext and HRMS on `version-15`
```

---

## 1. Setup

### 1.1 Install system packages

macOS (Homebrew):

```bash
brew update
brew install git redis mariadb@12.3 pkg-config mariadb-connector-c
echo 'export PATH="$(brew --prefix mariadb@12.3)/bin:$PATH"' >> ~/.zshrc
source ~/.zshrc
brew services start mariadb@12.3
brew services start redis
```

Ubuntu 24.04 / 26.04:

```bash
sudo apt update
sudo apt install -y git curl gpg lsb-release build-essential pkg-config xvfb libfontconfig
curl -LsS https://r.mariadb.com/downloads/mariadb_repo_setup | sudo bash -s -- --mariadb-server-version="mariadb-12.3"
curl -fsSL https://packages.redis.io/gpg | sudo gpg --dearmor -o /usr/share/keyrings/redis-archive-keyring.gpg
echo "deb [signed-by=/usr/share/keyrings/redis-archive-keyring.gpg] https://packages.redis.io/deb $(lsb_release -cs) main" | sudo tee /etc/apt/sources.list.d/redis.list
sudo apt update
sudo apt install -y mariadb-server mariadb-client libmariadb-dev redis
sudo systemctl enable --now mariadb redis-server
```

### 1.2 Install Node LTS and Yarn

```bash
curl -o- https://raw.githubusercontent.com/nvm-sh/nvm/v0.41.0/install.sh | bash
source ~/.nvm/nvm.sh
nvm install --lts
nvm alias default 'lts/*'
npm install -g yarn
```

### 1.3 Configure MariaDB

Add to `my.cnf` (macOS: `$(brew --prefix)/etc/my.cnf`, Ubuntu: `/etc/mysql/my.cnf`):

```ini
[mysqld]
character-set-client-handshake = FALSE
character-set-server = utf8mb4
collation-server = utf8mb4_unicode_ci
innodb_snapshot_isolation = OFF

[mysql]
default-character-set = utf8mb4
```

```bash
brew services restart mariadb@12.3           # macOS
sudo systemctl restart mariadb               # Ubuntu
sudo mariadb-secure-installation             # set a root password
```

### 1.4 Install bench

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
source ~/.local/bin/env
uv python install 3.14
uv tool install frappe-bench
bench --version
```

### 1.5 Create bench

```bash
bench init frappe-bench --frappe-branch version-15 --python "$(uv python find 3.14)"
cd frappe-bench
```

### 1.6 Get apps

```bash
bench get-app erpnext --branch version-15
bench get-app hrms --branch version-15
bench get-app https://github.com/yarsa/nepal-compliance.git --branch develop
```

## For Contributors: get your fork instead, then add upstream.

```bash
bench get-app https://github.com/<your-username>/nepal-compliance.git --branch develop
cd apps/nepal_compliance
git remote rename upstream origin
git remote add upstream https://github.com/yarsa/nepal-compliance.git
git remote -v
cd ../..
```

### 1.7 Create dev site

```bash
bench new-site nc.localhost --admin-password <admin-password> --mariadb-root-password <root-password>
bench --site nc.localhost install-app erpnext
bench --site nc.localhost install-app hrms
bench --site nc.localhost install-app nepal_compliance
bench --site nc.localhost set-config developer_mode 1
bench use nc.localhost
```

### 1.8 Bench Start

```bash
bench start
```

Open http://nc.localhost:8000 and log in as `Administrator` with `<admin-password>`.

In the setup wizard: Country `Nepal`, Currency `NPR`, fiscal year `Shrawan 1` to `Ashadh end`.

### 1.9 After pulling changes

```bash
bench --site nc.localhost migrate
bench build --app nepal_compliance
```

---

## 2. Tests

### 2.1 Install test dependencies

```bash
bench setup requirements --dev
```

### 2.2 Create test site

```bash
bench new-site tests.localhost --admin-password <admin-password> --mariadb-root-password <root-password>
bench --site tests.localhost install-app erpnext
bench --site tests.localhost install-app hrms
bench --site tests.localhost install-app nepal_compliance
bench --site tests.localhost set-config allow_tests true
bench --site tests.localhost set-config developer_mode 1
```

### 2.3 Run one test module

```bash
bench --site tests.localhost run-tests --module nepal_compliance.test.test_formatdate_patch
```

### 2.4 Run one test case or method

```bash
bench --site tests.localhost run-tests --module nepal_compliance.test.test_formatdate_patch --case TestPatchedFormatdate
bench --site tests.localhost run-tests --module nepal_compliance.test.test_formatdate_patch --test test_bs_tokens_still_render_bs
```

### 2.5 Run tests of one DocType

```bash
bench --site tests.localhost run-tests --doctype "Nepal Compliance Settings"
```

---

## 3. Full suite

### 3.1 Run all app tests

```bash
bench --site tests.localhost run-tests --app nepal_compliance
```

### 3.2 Stop at first failure

```bash
bench --site tests.localhost run-tests --app nepal_compliance --failfast
```

### 3.3 With coverage

```bash
bench --site tests.localhost run-tests --app nepal_compliance --coverage
```

### 3.4 With a JUnit report

```bash
bench --site tests.localhost run-tests --app nepal_compliance --junit-xml-output test-results.xml
```

### 3.5 After DocType or patch changes

```bash
bench --site all migrate
bench --site tests.localhost run-tests --app nepal_compliance
```

### 3.6 If test records fail to build (e.g. `Could not find Fiscal Year: _Test Fiscal Year 2013`)

```bash
bench setup requirements --dev
rm sites/tests.localhost/.test_log
bench --site tests.localhost run-tests --app nepal_compliance
```

### 3.7 Reset test site from scratch

```bash
bench --site tests.localhost reinstall --admin-password <admin-password> --mariadb-root-password <root-password> --yes
rm -f sites/tests.localhost/.test_log
bench --site tests.localhost run-tests --app nepal_compliance
```

---

## 4. Linter

Runs the same checks as the **Frappe Linter** workflow on GitHub: Frappe's Semgrep rules and the spell check. The first run downloads the tools to `~/.cache/nepal-compliance-lint`. Run these commands inside the app folder.

```bash
cd ~/frappe-bench/apps/nepal_compliance
scripts/lint.sh
```

It checks all your files, including uncommitted ones. To check one commit, add it: `scripts/lint.sh HEAD`.

### 4.1 Check automatically before every push

```bash
ln -s ../../scripts/pre-push .git/hooks/pre-push
```

A push with problems is stopped. To push anyway, use `git push --no-verify`.

---

# Next
* [Manual Install - Nepal Compliance](/docs/manual-install.md)
* [Docker Install - Nepal Compliance](/docs/docker-install.md)
* [Contributing](/CONTRIBUTING.md)
