\set ON_ERROR_STOP on
-- Run once as local PostgreSQL administrator; use a fresh development database.
SET password_encryption = 'scram-sha-256';
CREATE ROLE whim_migrator LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS;
CREATE ROLE whim_runtime LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS;
\password whim_migrator
\password whim_runtime
CREATE DATABASE whim_foundation;
REVOKE ALL ON DATABASE whim_foundation FROM PUBLIC;
GRANT CONNECT ON DATABASE whim_foundation TO whim_migrator, whim_runtime;
\connect whim_foundation
REVOKE ALL ON SCHEMA public FROM PUBLIC;
GRANT USAGE, CREATE ON SCHEMA public TO whim_migrator;
GRANT USAGE ON SCHEMA public TO whim_runtime;
