from pathlib import Path


def test_owned_boot_scan_avoids_unrelated_command_lines_and_other_instances(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]/'scripts'))
    import ac_boot_compat_isolated as boot
    class Process:
        def __init__(self,pid,name,args):self.pid=pid;self.info={'name':name};self.args=args
        def cmdline(self):
            if self.args is None:raise AssertionError('Unrelated process inspected')
            return self.args
    rows=[Process(1,'other.exe',None),Process(2,'MEmu.exe',['MEmu.exe','MEmu_2']),
          Process(3,'MEmu.exe',['MEmu.exe','MEmu_10']),Process(4,'MEmu.exe',['MEmu.exe','MEmu_1']),
          Process(5,'MEmuHeadless.exe',['headless','--startvm','owned-uuid'])]
    monkeypatch.setattr(boot.psutil,'process_iter',lambda attrs:iter(rows))
    assert boot.owned_instance_processes('{owned-uuid}')==[4,5]
