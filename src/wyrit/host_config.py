"""Load and validate the trusted host configuration without opening transports."""

from dataclasses import dataclass, field
import os
from pathlib import Path
import re
import tomllib
import warnings
from urllib.parse import urlsplit

from .budgets import DEFAULTS, RunBudgets
from .capabilities import _ID
from .capture import contains_credential
from .credentials import DESKTOP_TYPES, REMOTE_TYPES, SERVER_TYPES, Credentials, Reference, StoreConfig, valid_name
from .mcp_adapter import _TOOL_NAME


_HEADER_NAME = re.compile(r"[!#$%&'*+.^_`|~0-9A-Za-z-]+")
_ENV_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_ENV_KEY_PARTS = re.compile(r"[_ .-]+|(?<=[a-z])(?=[A-Z])")
_CREDENTIAL_PARTS = {
    "TOKEN", "KEY", "SECRET", "PASSWORD", "PASSWD", "PASS", "AUTH",
    "CREDENTIAL", "CREDENTIALS", "PAT", "PWD", "PGPASS",
}
_CREDENTIAL_SUFFIXES = ("TOKEN", "KEY", "SECRET", "PASSWORD", "CREDENTIAL", "CREDENTIALS")


def _names_credential(key: str) -> bool:
    for part in _ENV_KEY_PARTS.split(key):
        part = part.upper()
        # MONKEY is a plain word that happens to end in KEY.
        if part in _CREDENTIAL_PARTS or (part != "MONKEY" and part.endswith(_CREDENTIAL_SUFFIXES)):
            return True
    return False


def _is_secret_env(key, value, secret_keys):
    return key in secret_keys or _names_credential(key) or contains_credential(value)


CONFIG_KEYS = {"servers", "limits", "ledger_path", "worklets_path", "credentials", "app_tools"}
SERVER_KEYS = {"namespace", "transport", "expose", "exclude", "limits", "deny_writes", "capabilities", "enabled"}
TRANSPORT_KEYS = {"stdio": {"command", "args"}, "http": {"url", "headers"}}
APP_TOOLS_KEYS = {"enabled", "exclude", "secret_keys", "policy"}
POLICY_KEYS = {"classification", "deny_writes"}
CREDENTIAL_KEYS = {"default", "stores"}
STORE_KEYS = {"type", "cache_seconds"}
STORE_OPTIONS = {
    "file": {"path"}, "env": {"prefix"}, "aws": {"region", "prefix"},
    "gcp": {"project", "version"}, "azure": {"vault_url"},
    "vault": {"address", "mount", "path", "field", "namespace",
              "token_file", "role_id", "secret_id_file", "ca_bundle"},
    "1password": {"vault", "field", "items", "service_account_token_file"},
}
REFERENCE_KEYS = {"secret", "store", "prefix", "field"}
ENV_HEADER_KEYS = {"env", "prefix"}
LEGACY_WORKLETS_KEY = "recipes_path"


class ConfigError(ValueError):
    """An operator configuration error safe to report at startup."""


@dataclass(frozen=True)
class ServerConfig:
    name: str
    namespace: str
    transport: str
    expose: tuple[str, ...] | None
    command: str | None = None
    args: tuple[str, ...] = ()
    url: str | None = None
    headers: tuple[tuple[str, str | Reference], ...] = field(default=(), repr=False)
    limits: dict = field(default_factory=dict, compare=False)
    deny_writes: bool = True
    capabilities: dict = field(default_factory=dict)
    enabled: bool = True
    exclude: tuple[str, ...] = ()

    env: tuple[tuple[str, str], ...] = field(default=(), repr=False)
    source: str | None = None

    @property
    def selected_tools(self):
        if self.expose is None:
            return None
        return tuple(name for name in self.expose if name not in self.exclude)


@dataclass(frozen=True)
class HostConfig:
    servers: tuple[ServerConfig, ...]
    secrets: frozenset[str] = field(repr=False)
    limits: dict = field(default_factory=dict)
    ledger_path: Path | None = None
    worklets_path: Path | None = None
    credentials: Credentials = field(default_factory=Credentials)

    app_tools_enabled: bool = True
    app_tools_exclude: tuple[str, ...] = ()
    app_tools_report: tuple[str, ...] = ()
    app_tools_notice: str | None = None
    app_tools_secret_keys: tuple[str, ...] = ()

    app_tools_policy: dict = field(default_factory=dict)

    def budgets(self):
        return RunBudgets(dict(self.limits), {s.namespace: dict(s.limits) for s in self.servers})


def _keys(table, allowed, location):
    if not isinstance(table, dict):
        raise ConfigError(f"{location}: expected a table")
    for key in table.keys() - allowed:
        raise ConfigError(f"{location}.{key!r}: unknown field")


def _limits(table, location):
    _keys(table, DEFAULTS.keys(), location)
    for key, value in table.items():
        valid_type = type(value) is int or (type(value) is float and type(DEFAULTS[key]) is float)
        if not valid_type or not 0 < value <= 2**53 - 1:
            raise ConfigError(f"{location}.{key}: expected a positive {type(DEFAULTS[key]).__name__} limit")
    return dict(table)


def _ledger_path(value):
    if not isinstance(value, str) or not value.strip() or "\0" in value:
        raise ConfigError("config.ledger_path: expected a nonempty path")
    try:
        return Path(value).expanduser()
    except (OSError, RuntimeError):
        raise ConfigError("config.ledger_path: could not expand path") from None


def _valid_url(value):
    if not isinstance(value, str) or re.search(r"[\s\\\x00-\x1f\x7f]|%(?![0-9a-fA-F]{2})", value):
        return False
    try:
        url = urlsplit(value)
        authority = r"(?:\[[^\]]+\]|[^:\[\]@/?#%]+)(?::[0-9]+)?"
        return (
            url.scheme in {"http", "https"} and bool(url.hostname)
            and url.username is None and url.password is None and "#" not in value
            and re.fullmatch(authority, url.netloc) is not None and url.port != 0
        )
    except ValueError:
        return False


def _require_https_for_headers(url, headers, location):
    if headers and urlsplit(url).scheme != "https":
        raise ConfigError(f"{location}.headers: credential headers require HTTPS")


def _remote_options(kind, settings, location, directory):
    if kind not in ("vault", "1password"):
        return {}

    def string(key, default=None, pattern=r"[ -~]+"):
        value = settings.get(key, default)
        if not valid_name(value) or not re.fullmatch(pattern, value):
            raise ConfigError(f"{location}.{key}: invalid or missing setting")
        return value

    def file(key):
        if key in settings:
            return directory / string(key)
        return None

    if kind == "vault":
        address = settings.get("address")
        if (not _valid_url(address) or urlsplit(address).scheme != "https"
                or urlsplit(address).path not in ("", "/") or "?" in address):
            raise ConfigError(f"{location}.address: expected an HTTPS Vault origin")
        token_file = file("token_file")
        secret_id_file = file("secret_id_file")
        role_id = string("role_id") if "role_id" in settings else None
        if not (token_file and not role_id and not secret_id_file or
                not token_file and role_id and secret_id_file):
            raise ConfigError(f"{location}: specify token_file or both role_id and secret_id_file")
        return dict(
            address=address.rstrip("/"), mount=string("mount", "secret"),
            vault_path=string("path").strip("/") if settings.get("path", "") != "" else "",
            field=string("field"), namespace=string("namespace") if "namespace" in settings else None,
            token_file=token_file, role_id=role_id, secret_id_file=secret_id_file,
            ca_bundle=file("ca_bundle"),
        )

    items = settings.get("items", {})
    if not isinstance(items, dict) or any(not valid_name(k) or not valid_name(v) for k, v in items.items()):
        raise ConfigError(f"{location}.items: expected a mapping of credential names to item names")
    return dict(
        vault=string("vault"), field=string("field", "password"),
        items=tuple(sorted(items.items())), token_file=file("service_account_token_file"),
    )


def _credentials(table, config_directory):
    _keys(table, CREDENTIAL_KEYS, "credentials")
    stores = table.get("stores", {})
    if not isinstance(stores, dict):
        raise ConfigError("credentials.stores: expected a table")
    definitions = []
    for name, settings in stores.items():
        location = f"credentials.stores.{name!r}"
        if name == "auto" or not valid_name(name):
            raise ConfigError("credentials.stores: invalid store name")
        _keys(settings, STORE_KEYS | set().union(*STORE_OPTIONS.values()), location)
        kind = settings.get("type")
        kinds = DESKTOP_TYPES + SERVER_TYPES + REMOTE_TYPES
        if kind not in kinds:
            raise ConfigError(f"{location}.type: expected one of {', '.join(kinds)}")
        _keys(settings, STORE_KEYS | STORE_OPTIONS.get(kind, set()), location)
        region = settings.get("region")
        project = settings.get("project")
        version = settings.get("version", "latest")
        vault_url = settings.get("vault_url")
        if kind == "aws" and (not isinstance(region, str) or not re.fullmatch(r"[a-z0-9-]+", region)):
            raise ConfigError(f"{location}.region: expected an AWS region")
        if kind == "gcp":
            if not isinstance(project, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", project):
                raise ConfigError(f"{location}.project: expected a Google Cloud project ID or number")
            if type(version) is int and version > 0:
                version = str(version)
            if not isinstance(version, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", version):
                raise ConfigError(f"{location}.version: expected a secret version or alias")
        if kind == "azure" and (
            not _valid_url(vault_url) or urlsplit(vault_url).scheme != "https"
            or urlsplit(vault_url).path not in ("", "/") or "?" in vault_url
        ):
            raise ConfigError(f"{location}.vault_url: expected an HTTPS vault origin")
        path = settings.get("path", "/run/secrets") if kind == "file" else "/run/secrets"
        if not isinstance(path, str) or not path.strip() or "\0" in path:
            raise ConfigError(f"{location}.path: expected a nonempty directory path")
        prefix = settings.get("prefix", "")
        prefix_pattern = re.compile(r"[A-Za-z0-9/_+=.@-]+") if kind == "aws" else _ENV_NAME
        if not isinstance(prefix, str) or (prefix and not prefix_pattern.fullmatch(prefix)):
            raise ConfigError(f"{location}.prefix: invalid store prefix")
        seconds = settings.get("cache_seconds", 300)
        if type(seconds) not in (int, float) or not 0 <= seconds <= 2**53 - 1:
            raise ConfigError(f"{location}.cache_seconds: expected nonnegative seconds")
        definitions.append((name, StoreConfig(
            kind, seconds, config_directory / path, prefix,
            region=region, project=project, version=version, vault_url=vault_url,
            **_remote_options(kind, settings, location, config_directory),
        )))
    default = table.get("default", "auto")
    if default != "auto" and (not valid_name(default) or default not in stores):
        raise ConfigError("credentials.default: expected auto or a configured store name")
    return Credentials(default, tuple(sorted(definitions)))


def _reference(reference, location, credentials):
    if (not valid_name(reference.name) or not isinstance(reference.prefix, str)
            or not re.fullmatch(r"[ -~]*", reference.prefix)):
        raise ConfigError(f"{location}: invalid credential name or prefix")
    if reference.store is not None and (
        not valid_name(reference.store)
        or reference.store not in dict(credentials.stores) and reference.store != "auto"
    ):
        raise ConfigError(f"{location}.store: expected a configured store name or auto")

    if reference.field is not None and (
        not valid_name(reference.field) or credentials.selection(reference.store)[1] not in ("aws", "vault", "1password")
    ):
        raise ConfigError(f"{location}.field: expected a nonempty field name for an AWS, Vault or 1Password store")


def _headers(table, location, environ, secrets, credentials, *, enabled):
    if not isinstance(table, dict):
        raise ConfigError(f"{location}: expected a table")
    headers = {}
    names = set()
    for name, reference in table.items():
        if not _HEADER_NAME.fullmatch(name):
            raise ConfigError(f"{location}: invalid HTTP header name")
        header = f"{location}.{name}"
        if name.lower() in names:
            raise ConfigError(f"{header}: duplicate HTTP header")
        names.add(name.lower())
        if isinstance(reference, str):
            raise ConfigError(f"{header}: use a credential or environment reference for the header value")
        if isinstance(reference, dict) and "secret" in reference:
            _keys(reference, REFERENCE_KEYS, header)
            selection = Reference(reference["secret"], reference.get("store"),
                                  reference.get("prefix", ""), reference.get("field"))
            _reference(selection, header, credentials)
            headers[name] = selection
            continue
        _keys(reference, ENV_HEADER_KEYS, header)
        env = reference.get("env")
        if not isinstance(env, str) or not _ENV_NAME.fullmatch(env):
            raise ConfigError(f"{header}.env: expected an environment variable name")
        prefix = reference.get("prefix", "")
        if not isinstance(prefix, str) or not re.fullmatch(r"[ -~]*", prefix):
            raise ConfigError(f"{header}.prefix: expected printable ASCII text")
        if not enabled:
            continue
        secret = environ.get(env)
        if not secret:
            raise ConfigError(f"{header}.env: missing or empty environment variable {env}")
        value = prefix + secret
        if not re.fullmatch(r"[ -~]+", value) or value != value.strip():
            raise ConfigError(f"{header}.env: invalid HTTP header value")
        headers[name] = value
        secrets.add(secret)
    return tuple(headers.items())


def _write_policy(table, location, expose):
    deny_writes = table.get("deny_writes", True)
    if type(deny_writes) is not bool:
        raise ConfigError(f"{location}.deny_writes: expected a boolean")
    return {
        "deny_writes": deny_writes,
        "capabilities": _tool_policies(table.get("capabilities", {}), f"{location}.capabilities", expose),
    }


def _tool_policies(policies, location, expose=None, *, allowed=POLICY_KEYS):
    if not isinstance(policies, dict):
        raise ConfigError(f"{location}: expected a table")
    for name, policy in policies.items():
        if (not isinstance(name, str) or not _TOOL_NAME.fullmatch(name)
                or (expose is not None and name not in expose)):
            raise ConfigError(f"{location}: expected an exposed MCP tool name")
        tool = f"{location}.{name!r}"
        _keys(policy, allowed, tool)
        if "classification" in policy and policy["classification"] not in ("read", "write"):
            raise ConfigError(f"{tool}.classification: expected 'read' or 'write'")
        if "deny_writes" in policy and type(policy["deny_writes"]) is not bool:
            raise ConfigError(f"{tool}.deny_writes: expected a boolean")
    return {name: dict(policy) for name, policy in policies.items()}


def _server(name, table, environ, secrets, credentials, *, resolve_environment=None):
    location = f"servers.{name!r}"
    enabled = table.get("enabled", True)
    if type(enabled) is not bool:
        raise ConfigError(f"{location}.enabled: expected a boolean")
    _keys(table, SERVER_KEYS | set().union(*TRANSPORT_KEYS.values()), location)
    limits = _limits(table.get("limits", {}), f"{location}.limits")
    namespace = table.get("namespace")
    if not isinstance(namespace, str) or not _ID.fullmatch(namespace):
        raise ConfigError(f"{location}.namespace: expected a capability prefix")
    transport = table.get("transport")
    expose = table.get("expose")
    if expose == "all":
        expose = None
    elif (
        isinstance(expose, list)
        and all(isinstance(tool, str) and _TOOL_NAME.fullmatch(tool) for tool in expose)
        and len(set(expose)) == len(expose)
    ):
        expose = tuple(expose)
    else:
        raise ConfigError(f"{location}.expose: expected 'all' or a list of unique tool names")

    exclude = table.get("exclude", [])
    if (not isinstance(exclude, list)
            or any(not isinstance(tool, str) or not _TOOL_NAME.fullmatch(tool) for tool in exclude)
            or len(set(exclude)) != len(exclude)):
        raise ConfigError(f"{location}.exclude: expected a list of unique tool names")
    policy = _write_policy(table, location, expose)
    if transport == "stdio":
        _keys(table, SERVER_KEYS | TRANSPORT_KEYS["stdio"], location)
        command = table.get("command")
        if not isinstance(command, str) or not command.strip() or "\0" in command:
            raise ConfigError(f"{location}.command: expected a nonempty executable name")
        args = table.get("args", [])
        if not isinstance(args, list) or any(not isinstance(arg, str) or "\0" in arg for arg in args):
            raise ConfigError(f"{location}.args: expected a list of argument strings")
        return ServerConfig(name, namespace, transport, expose, command=command,
                            args=tuple(args), limits=limits, enabled=enabled, exclude=tuple(exclude), **policy)
    if transport == "http":
        _keys(table, SERVER_KEYS | TRANSPORT_KEYS["http"], location)
        url = table.get("url")
        if not _valid_url(url):
            raise ConfigError(f"{location}.url: expected a valid HTTP(S) URL without userinfo or a fragment")
        header_table = table.get("headers", {})
        _require_https_for_headers(url, header_table, location)
        headers = _headers(
            header_table, f"{location}.headers", environ, secrets, credentials,
            enabled=enabled if resolve_environment is None else resolve_environment,
        )
        return ServerConfig(name, namespace, transport, expose, url=url,
                            headers=headers, limits=limits, enabled=enabled, exclude=tuple(exclude), **policy)
    raise ConfigError(f"{location}.transport: expected 'stdio' or 'http'")


def load_config(path, *, resolve_environment=True, test_server=None) -> HostConfig:
    """Read TOML and resolve legacy environment references."""
    try:
        data = tomllib.loads(Path(path).read_text(encoding="utf-8"))
    except OSError:
        raise ConfigError("config: could not read the TOML file") from None
    except ValueError:
        raise ConfigError("config: invalid TOML") from None
    if LEGACY_WORKLETS_KEY in data:
        if "worklets_path" in data:
            raise ConfigError("Use only worklets_path. Remove recipes_path from the config.")
        warnings.warn("The recipes_path key is now called worklets_path.", UserWarning)
        data["worklets_path"] = data.pop(LEGACY_WORKLETS_KEY)
    _keys(data, CONFIG_KEYS, "config")
    config_directory = Path(path).absolute().parent
    credentials = _credentials(data.get("credentials", {}), config_directory)
    limits = _limits(data.get("limits", {}), "config.limits")
    path_value = data.get("ledger_path")
    ledger_path = config_directory / _ledger_path(path_value) if path_value is not None else None
    worklets_value = data.get("worklets_path")
    if worklets_value is not None and (
        not isinstance(worklets_value, str) or not worklets_value.strip() or "\0" in worklets_value
    ):
        raise ConfigError("config.worklets_path: expected a directory path")
    worklets_path = config_directory / worklets_value if worklets_value is not None else None
    tables = data.get("servers", {})
    if not isinstance(tables, dict):
        raise ConfigError("config.servers: expected a table")
    environ = dict(os.environ)
    secrets = set()
    namespaces = set()
    servers = []
    for name, table in tables.items():
        resolve = None if resolve_environment else False
        if test_server is not None:
            resolve = name == test_server
        server = _server(name, table, environ, secrets, credentials, resolve_environment=resolve)
        if server.namespace in namespaces:
            raise ConfigError(f"servers.{name!r}.namespace: duplicate namespace")
        namespaces.add(server.namespace)
        servers.append(server)
    app_tools = data.get("app_tools", {})
    _keys(app_tools, APP_TOOLS_KEYS, "app_tools")
    enabled = app_tools.get("enabled", True)
    exclude = app_tools.get("exclude", [])
    secret_keys = app_tools.get("secret_keys", [])
    if type(enabled) is not bool:
        raise ConfigError("app_tools.enabled must be a boolean.")
    if not isinstance(exclude, list) or any(not isinstance(name, str) or not name for name in exclude):
        raise ConfigError("app_tools.exclude must be a list of server names.")
    if not isinstance(secret_keys, list) or any(
        not isinstance(key, str) or not _ENV_NAME.fullmatch(key) for key in secret_keys
    ):
        raise ConfigError("app_tools.secret_keys must be a list of environment variable names.")
    policies = app_tools.get("policy", {})
    if not isinstance(policies, dict):
        raise ConfigError("app_tools.policy must be a table.")
    app_policies = {}
    for name, policy in policies.items():
        location = f"app_tools.policy.{name!r}"
        _keys(policy, {"tools"}, location)
        app_policies[name] = _tool_policies(policy.get("tools", {}), f"{location}.tools",
                                           allowed={"classification"})
    return HostConfig(tuple(servers), frozenset(secrets), limits, ledger_path, worklets_path,
                      credentials, enabled, tuple(exclude), app_tools_secret_keys=tuple(secret_keys),
                      app_tools_policy=app_policies)


def validate_config(config):
    """Validate a resolved configuration before it can change live sessions."""
    if (not isinstance(config, HostConfig) or not isinstance(config.servers, tuple)
            or not isinstance(config.secrets, frozenset)
            or any(not isinstance(secret, str) or not secret for secret in config.secrets)):
        raise ConfigError("config: expected a resolved HostConfig")
    _limits(config.limits, "config.limits")
    if not isinstance(config.credentials, Credentials):
        raise ConfigError("config.credentials: expected credential store configuration")
    if config.ledger_path is not None:
        if not isinstance(config.ledger_path, Path):
            raise ConfigError("config.ledger_path: expected a resolved path")
        _ledger_path(str(config.ledger_path))
    if config.worklets_path is not None and (
        not isinstance(config.worklets_path, Path) or "\0" in str(config.worklets_path)
    ):
        raise ConfigError("config.worklets_path: expected a resolved path")
    names = set()
    namespaces = set()
    for server in config.servers:
        if (not isinstance(server, ServerConfig) or not isinstance(server.name, str)
                or not isinstance(server.namespace, str)
                or not isinstance(server.exclude, tuple)
                or not isinstance(server.args, tuple) or not isinstance(server.headers, tuple)
                or (server.expose is not None and not isinstance(server.expose, tuple))):
            raise ConfigError("config.servers: invalid resolved server")
        if server.name in names or server.namespace in namespaces:
            raise ConfigError("config.servers: duplicate server name or namespace")
        names.add(server.name)
        namespaces.add(server.namespace)
        table = {
            "namespace": server.namespace, "transport": server.transport, "limits": server.limits,
            "deny_writes": server.deny_writes, "capabilities": server.capabilities,
            "enabled": server.enabled,
            "exclude": list(server.exclude),
            "expose": "all" if server.expose is None else list(server.expose),
        }
        if server.transport == "stdio" and server.url is None and not server.headers:
            table.update(command=server.command, args=list(server.args))
        elif server.transport == "http" and server.command is None and not server.args:
            table["url"] = server.url
            header_names = set()
            for header in server.headers:
                if not isinstance(header, tuple) or len(header) != 2:
                    raise ConfigError("config.servers: invalid resolved HTTP header")
                name, value = header
                if (not isinstance(name, str) or not _HEADER_NAME.fullmatch(name) or name.lower() in header_names):
                    raise ConfigError("config.servers: invalid resolved HTTP header")
                header_names.add(name.lower())
                if isinstance(value, Reference):
                    _reference(value, "config.servers.headers", config.credentials)
                elif (not isinstance(value, str) or not re.fullmatch(r"[ -~]+", value)
                      or value != value.strip() or not any(value.endswith(secret) for secret in config.secrets)):
                    raise ConfigError("config.servers: invalid resolved HTTP header")
        else:
            raise ConfigError("config.servers: invalid resolved transport")
        if server.env and (server.transport != "stdio" or not server.source
                           or any(not isinstance(key, str) or not _ENV_NAME.fullmatch(key)
                                  or not isinstance(value, str) or "\0" in value
                                  or (value and _is_secret_env(key, value, config.app_tools_secret_keys)
                                      and value not in config.secrets)
                                  for key, value in server.env)):
            raise ConfigError("Invalid app server environment.")
        _server(server.name, table, {}, set(), config.credentials)
        if server.transport == "http":
            _require_https_for_headers(server.url, server.headers, f"servers.{server.name!r}")
