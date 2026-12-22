-- Manual PostgreSQL setup (run as a superuser, e.g.  psql -U postgres -f database/setup.sql ).
-- Replace the password BEFORE running, and use the same one in DATABASE_URL.
CREATE USER arzadzz_user WITH PASSWORD 'CHANGE_ME';
CREATE DATABASE arzadzz OWNER arzadzz_user ENCODING 'UTF8';
GRANT ALL PRIVILEGES ON DATABASE arzadzz TO arzadzz_user;
