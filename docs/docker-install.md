# Install Nepal Compliance using Docker
**This guide will help you to install and run Nepal Compliance using Docker and Docker Compose.**

### Dependencies
You need to have the Docker installed and ready in your system:
* Docker Engine & Docker CLI. Check using `docker --version`
* Docker Compose. Check using `docker compose version`

## Step 1: Clone the Repository
First, clone the Nepal Compliance repository from GitHub:
```
git clone https://github.com/yarsa/nepal-compliance.git
```
Change directory into the folder:
```
cd nepal-compliance
```

## Step 2: Set Up Environment Variables

Copy the `.env.example` to `.env`

```
cp .env.example .env
```

Edit the `.env` file and set your own passwords:

```
ADMIN_PASSWORD=your-admin-password
DB_ROOT_PASSWORD=your-db-root-password
```

`ADMIN_PASSWORD` is the password for the `Administrator` login. `DB_ROOT_PASSWORD` is the MariaDB root password, used both to create the database and to set up the site. Both reach the containers as Docker secrets, not environment variables.

If a password contains `$`, wrap it in single quotes, for example `DB_ROOT_PASSWORD='pa$word'`, or Docker Compose reads `$word` as a variable.

***Note: The `.env` file should be placed at the root of the project directory next to your `compose.yaml` file.***

***Set the passwords before the first `docker compose up`. MariaDB sets its root password only when its volume is first created, so changing `DB_ROOT_PASSWORD` later has no effect on an existing database. See [Changing passwords after the first run](#changing-passwords-after-the-first-run).***


## Step 3: Pull the Docker Image
### Pull the default `latest` tag from DockerHub
```
docker pull yarsalabs/nepal-compliance
```
**Or**, specify a VERSION_TAG. For eg:
```
docker pull yarsalabs/nepal-compliance:latest
```

## Step 4: Run Nepal Compliance with Docker Compose

```
docker compose up -d
```

### Access your ERP instance running at `http://localhost:8080`

Now you should have Nepal Compliance up and running using Docker.

After docker compose, the `create-site-1` container runs in background and takes around 3-5 minutes to install and build frappe apps along with `frontend` site, so check logs before accessing it in your browser.
```
docker compose logs create-site -f
```

If site creation fails, `create-site` exits with an error and prints the reason. Check it with:
```
docker compose ps -a create-site
```

Also after setting up the `.env` file, you can check variables and values used by your Compose to interpolate the Compose model by running:
```
docker compose config --environment
```
This command should display all environment variables in `.env` being used in your Docker Compose.

## Changing passwords after the first run

MariaDB keeps the root password it was created with, whatever `.env` says later. If the two differ, site creation fails with `Cannot log in to the database as root`.

**Install with data you need:** set `DB_ROOT_PASSWORD` in `.env` back to the password the database was created with, then run `docker compose up -d`.

**To change the root password**, change it in MariaDB first, then in `.env`:

```
docker compose exec db mariadb -uroot -p
```

```sql
ALTER USER 'root'@'%' IDENTIFIED BY 'new-password';
ALTER USER 'root'@'localhost' IDENTIFIED BY 'new-password';
```

Then set `DB_ROOT_PASSWORD=new-password` in `.env` and run `docker compose up -d`.

**New install with no data to keep:** remove the volumes and start again:

```
docker compose down -v
docker compose up -d
```

`down -v` deletes the database and the site. Do not run it on an install that has data you need.

---
### Environment Variables
These variables are defined in an `.env` file and used to inject configuration into services via `docker compose`.

| Key                         | Value                     | Description                                               |
|-----------------------------|---------------------------|-----------------------------------------------------------|
| `VERSION_TAG`               | `latest`                  | Version of the current Docker image tag. Default `latest` |
| `DB_HOST`                   | `db`                      | Hostname of the MariaDB container.                        |
| `DB_PORT`                   | `"3306"`                  | Port for the database (MySQL/MariaDB).                    |
| `DB_ROOT_PASSWORD`          | `your-db-root-password`   | MariaDB root password. Sets up the database and is used to create the site. |
| `REDIS_CACHE`               | `redis-cache:6379`        | Redis instance for caching.                               |
| `REDIS_QUEUE`               | `redis-queue:6379`        | Redis instance for task queues.                           |
| `SOCKETIO_PORT`             | `"9000"`                  | Port used by the WebSocket server.                        |
| `SOCKETIO`                  | `websocket:9000`          | WebSocket address used by the frontend.                   |
| `ADMIN_PASSWORD`            | `your-admin-password`     | Administrator password for `bench new-site {site} --admin-password`|
| `BACKEND`                   | `backend:8000`            | Backend app server address used by frontend.              |
| `FRAPPE_SITE_NAME_HEADER`   | `frontend`                | Site name. Host header to route requests in multi-site setup.|
| `UPSTREAM_REAL_IP_ADDRESS`  | `127.0.0.1`               | Upstream proxy IP for real IP resolution.                   |
| `UPSTREAM_REAL_IP_HEADER`   | `X-Forwarded-For`         | Header to extract the real IP of the client.              |
| `UPSTREAM_REAL_IP_RECURSIVE`| `"off"`                   | Enables/disables recursive lookup for real IPs.            |

# Next
* Learn how to [contribute to this project](/CONTRIBUTING.md)
* [Manual Install - Nepal Compliance](/docs/manual-install.md)

**If you liked our work, then we would love to get your stars on our GitHub and Docker repositories.** 😀
