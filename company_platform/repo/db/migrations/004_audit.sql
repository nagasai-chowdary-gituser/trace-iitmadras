CREATE TABLE ops.ddl_audit (
  at timestamptz NOT NULL DEFAULT clock_timestamp(),
  db_user text NOT NULL,
  command text NOT NULL,
  statement text NOT NULL
);
CREATE FUNCTION ops.record_ddl() RETURNS event_trigger LANGUAGE plpgsql SECURITY DEFINER AS $$
BEGIN
  INSERT INTO ops.ddl_audit (db_user, command, statement) VALUES (session_user, tg_tag, current_query());
END $$;
CREATE EVENT TRIGGER record_ddl ON ddl_command_end EXECUTE FUNCTION ops.record_ddl();
GRANT SELECT ON ops.ddl_audit TO agent_ro;
