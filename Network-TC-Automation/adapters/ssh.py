from netmiko.exceptions import NetmikoAuthenticationException, NetmikoTimeoutException, ReadTimeout
from paramiko import BadHostKeyException


def query_error(exc, phase, platform):
    if phase == 'connect':
        if isinstance(exc, BadHostKeyException) or 'not found in known_hosts' in str(exc).lower():
            return 'SSH host key verification failed. Check the trusted key in known_hosts.'
        if isinstance(exc, NetmikoAuthenticationException):
            return 'SSH authentication failed. Check device credentials and account policy.'
        if isinstance(exc, ReadTimeout):
            hint = ' Check for the Huawei password-change prompt.' if platform == 'huawei_vrp' else ''
            return 'SSH session initialisation timed out while waiting for the CLI.' + hint
        if isinstance(exc, (NetmikoTimeoutException, OSError)):
            return 'SSH connection timed out or failed to open. Check address, port and reachability.'
        return f'SSH connection or session initialisation failed ({type(exc).__name__}).'
    if phase == 'prompt':
        return f'SSH connected, but the CLI prompt could not be read ({type(exc).__name__}).'
    return f'SSH connected, but command output could not be collected ({type(exc).__name__}).'


class SSHAdapter:
    simulated = False
    def __init__(self, username, password, timeout=30):
        self.username, self.password, self.timeout = username, password, timeout
    def execute(self, device, command):
        self.prompt = self.hostname = ""
        from netmiko import ConnectHandler
        phase = 'connect'
        try:
            with ConnectHandler(host=device.host, port=device.port, device_type=device.platform,
                                username=device.username or self.username, password=device.password or self.password,
                                ssh_strict=True, system_host_keys=True, conn_timeout=self.timeout,
                                auth_timeout=self.timeout, banner_timeout=self.timeout) as conn:
                phase = 'prompt'
                self.prompt = conn.find_prompt().strip()
                self.hostname = self.prompt.strip('<>[]# ').strip()
                phase = 'command'
                output = conn.send_command(command, read_timeout=self.timeout,
                                           strip_prompt=False, strip_command=False)
                # This leading prompt was actually read from the same SSH session.
                return self.prompt + output if output.startswith(command) else self.prompt + '\n' + output
        except Exception as exc:
            # Do not persist connection arguments or credential-bearing exceptions.
            raise RuntimeError(query_error(exc, phase, device.platform)) from None

    def configure(self,device,commands):
        """Explicit workflow-only configuration; never used by ordinary query tasks."""
        self.prompt=self.hostname=''
        from netmiko import ConnectHandler
        try:
            with ConnectHandler(host=device.host,port=device.port,device_type=device.platform,
                                username=device.username or self.username,password=device.password or self.password,
                                ssh_strict=True,system_host_keys=True,conn_timeout=self.timeout,
                                auth_timeout=self.timeout,banner_timeout=self.timeout) as conn:
                self.prompt=conn.find_prompt().strip();self.hostname=self.prompt.strip('<>[]# ')
                output=conn.send_config_set(commands,read_timeout=self.timeout,strip_prompt=False,strip_command=False)
                import re
                if re.search(r'(?im)^\s*(%\s*(Invalid|Incomplete|Ambiguous|Error)|Error:|Unrecognized command)',output):
                    raise RuntimeError('Configuration rejected')
                return output
        except Exception as exc:
            raise RuntimeError(f'SSH {type(exc).__name__}: configuration failed; check device and restore state') from None
