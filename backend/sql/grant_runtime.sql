\set ON_ERROR_STOP on
\connect whim_foundation
BEGIN;
GRANT SELECT ON public.users, public.sessions, public.identity_tokens, public.user_preferences TO whim_runtime;
GRANT INSERT (id,email,password_hash,display_name) ON public.users TO whim_runtime;
GRANT UPDATE (email,password_hash,display_name,status,email_verified_at,updated_at) ON public.users TO whim_runtime;
GRANT INSERT (id,user_id,token_hash,expires_at,idle_expires_at) ON public.sessions TO whim_runtime;
GRANT INSERT (id,user_id,token_hash,purpose,expires_at) ON public.identity_tokens TO whim_runtime;
GRANT INSERT (id,user_id,timezone,locale,reduced_motion,audio_enabled) ON public.user_preferences TO whim_runtime;
GRANT UPDATE (revoked_at,idle_expires_at) ON public.sessions TO whim_runtime;
GRANT UPDATE (consumed_at) ON public.identity_tokens TO whim_runtime;
GRANT UPDATE (timezone,locale,reduced_motion,audio_enabled,updated_at) ON public.user_preferences TO whim_runtime;
REVOKE ALL ON public.alembic_version FROM whim_runtime, PUBLIC;
COMMIT;
