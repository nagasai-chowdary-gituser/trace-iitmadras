"""What the agent can ask of any platform, whether it is live or a folder of files."""


class Unavailable(Exception):
    """This kind of information does not exist for the incident being investigated."""


class Source:
    name = "source"

    def _missing(self, what):
        raise Unavailable(f"{what} is not available for this incident")

    def availability(self):
        """{'logs': True, ...} for every kind of information."""
        raise NotImplementedError

    def search_logs(self, pattern=None, level=None, service=None, since=None, until=None, order="newest", limit=60):
        self._missing("logs")

    def job_history(self, job=None, status=None, since=None, until=None, limit=30):
        self._missing("job history")

    def sql(self, query):
        self._missing("SQL access")

    def schema(self, name=None):
        self._missing("schema")

    def list_files(self, folder=None):
        self._missing("code and config")

    def read_file(self, path, start=1, end=None):
        self._missing("code and config")

    def search_code(self, pattern):
        self._missing("code and config")

    def list_changes(self, path=None, since=None, limit=20):
        self._missing("change history")

    def show_change(self, change):
        self._missing("change history")

    def lineage(self):
        self._missing("lineage")

    def replay_plan(self, change_ref, as_of=None):
        return None

    def base(self):
        """The state of the code that a recommendation is written for, or None."""
        return None

    def raw_file(self, path, base=None):
        """The unmasked content, only for checking and diffing in code. None if there is no such file."""
        return None

    def notes(self):
        """Anything the investigator should know about how this source works."""
        return ""
