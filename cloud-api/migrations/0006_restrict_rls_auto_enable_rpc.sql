-- Restrict direct RPC execution of the SECURITY DEFINER event-trigger function.
-- The DDL event trigger continues to invoke it; this only removes API-role access.
DO $$
BEGIN
    IF to_regprocedure('public.rls_auto_enable()') IS NOT NULL THEN
        EXECUTE 'REVOKE EXECUTE ON FUNCTION public.rls_auto_enable() FROM PUBLIC';
        IF to_regrole('anon') IS NOT NULL THEN
            EXECUTE 'REVOKE EXECUTE ON FUNCTION public.rls_auto_enable() FROM anon';
        END IF;
        IF to_regrole('authenticated') IS NOT NULL THEN
            EXECUTE 'REVOKE EXECUTE ON FUNCTION public.rls_auto_enable() FROM authenticated';
        END IF;
    END IF;
END
$$;
