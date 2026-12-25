"""Run the actual release smoke script before/after an isolated API restart."""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from test_http_integration import env_for, local_api, REPO_ROOT
from scripts.release_smoke import PASSWORD, APP_ROOT, RUNTIME_ASSETS, verify_static_assets


class ReleaseSmokeTests(unittest.TestCase):
    def test_expanded_smoke_before_and_after(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            env = env_for(root, K01_LOGIN_PASSWORD=PASSWORD)
            for phase in ("before", "after"):
                with local_api(env) as port:
                    result = subprocess.run(
                        [sys.executable, "scripts/release_smoke.py", "--port", str(port),
                         "--phase", phase],
                        cwd=REPO_ROOT, env=env, capture_output=True, text=True, timeout=30,
                    )
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertIn(f"K-01 loopback smoke ({phase}): OK", result.stdout)
                    self.assertIn(f"K-01 static assets: {len(RUNTIME_ASSETS)} exact source files verified", result.stdout)

    def test_static_asset_checks_reject_stale_or_missing_runtime_file(self):
        def answer(port, path):
            name = "index.html" if path == "/app/" else path.rsplit("/", 1)[-1]
            return 200, {}, (APP_ROOT / name).read_bytes()
        with patch("scripts.release_smoke.request", side_effect=answer) as remote:
            verify_static_assets(8000)
            paths = [call.args[1] for call in remote.call_args_list]
            self.assertIn("/app/neural-volume.js", paths)
            self.assertIn("/app/sw.js", paths)
            self.assertEqual(len(paths), len(RUNTIME_ASSETS))

        for status, content in ((200,b"stale renderer"),(404,b"not found"),(302,b"redirect")):
            def bad(port, path):
                if path == "/app/neural-volume.js":
                    return status, {}, content
                return answer(port,path)
            with self.subTest(status=status), patch("scripts.release_smoke.request", side_effect=bad):
                with self.assertRaisesRegex(RuntimeError, r"runtime asset neural-volume.js"):
                    verify_static_assets(8000)

    def test_legacy_attachment_reads_health_before_login(self):
        from scripts.attachment_release_smoke import refuse_old
        with patch("scripts.attachment_release_smoke.wait_healthy",side_effect=RuntimeError("not healthy")) as health, \
                patch("scripts.attachment_release_smoke.login") as login:
            with self.assertRaisesRegex(RuntimeError,"not healthy"):
                refuse_old(8000,3)
            health.assert_called_once_with(8000)
            login.assert_not_called()

    def test_expanded_v2_folder_smoke_migration_and_recovery(self):
        from memory.folders import create_folder_staging
        from memory.recovery import export_bundle,restore_bundle
        from memory.sqlite_store import MemoryStore
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            env=env_for(root,K01_LOGIN_PASSWORD=PASSWORD)
            with local_api(env) as port:
                result=subprocess.run([sys.executable,"scripts/release_smoke.py","--port",str(port),"--phase","before"],
                    cwd=REPO_ROOT,env=env,capture_output=True,text=True,timeout=30)
                self.assertEqual(result.returncode,0,result.stderr)
                self.assertIn("K-01 local reminder persistence: OK",result.stdout)
            target=root/"folder-v2.sqlite3"
            create_folder_staging(root/"memory.sqlite3",target)
            self.assertEqual(MemoryStore.verify_backup(root/"memory.sqlite3")["schema_version"],1)
            staged={**env,"MEMORY_DB_PATH":str(target)}
            for phase in ("before","after"):
                with local_api(staged) as port:
                    result=subprocess.run([sys.executable,"-m","scripts.folder_release_smoke","--port",str(port),"--phase",phase],
                        cwd=REPO_ROOT,env=staged,capture_output=True,text=True,timeout=30)
                    self.assertEqual(result.returncode,0,result.stderr)
                    self.assertIn(f"K-01 v2 folder loopback smoke ({phase}): OK",result.stdout)
            report=export_bundle(target,root/"v2-backup",None,root/"agent.sqlite3")
            self.assertEqual(report["row_counts"]["memory_folders"],3)
            self.assertEqual(report["row_counts"]["memory_folder_items"],1)
            rebuilt=restore_bundle(root/"v2-backup",root/"v2-restored")
            self.assertEqual(rebuilt,report)

    def test_v3_v4_memory_and_agent_staged_recreate_boot_restored_exact_fixture(self):
        import hashlib
        from memory.folders import create_folder_staging
        from memory.links import create_link_staging
        from memory.attachments import create_attachment_staging
        from scripts.attachment_release_smoke import refuse_old, smoke_v4
        from memory.recovery import export_bundle,restore_bundle
        from memory.sqlite_store import MemoryStore
        from scripts.link_release_smoke import smoke_v3
        from scripts.release_smoke import smoke
        from scripts.folder_release_smoke import smoke_v2

        def fingerprint(path):
            return {p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in
                    (path,Path(str(path)+"-wal"),Path(str(path)+"-journal")) if p.exists() and (p==path or p.stat().st_size)}

        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            env=env_for(root,K01_LOGIN_PASSWORD=PASSWORD)
            with local_api(env) as port:
                smoke(port,"before")
                refuse_old(port,1)
            v1=root/"memory.sqlite3";v1_original=fingerprint(v1)
            v2=root/"folders.sqlite3";create_folder_staging(v1,v2)
            v2env={**env,"MEMORY_DB_PATH":str(v2)}
            with local_api(v2env) as port:smoke_v2(port,"before")
            with local_api(v2env) as port:
                smoke_v2(port,"after")
                refuse_old(port,2)
            v2_original=fingerprint(v2)
            v3=root/"links.sqlite3";create_link_staging(v2,v3)
            v3env={**env,"MEMORY_DB_PATH":str(v3)}
            with local_api(v3env) as port:before=smoke_v3(port,"before")
            with local_api(v3env) as port:
                after=smoke_v3(port,"after")
                refuse_old(port,3)
            self.assertEqual(before,after)
            manifest=export_bundle(v3,root/"v3-backup",None,root/"agent.sqlite3")
            self.assertEqual(manifest["row_counts"]["memory_links"],2)
            self.assertEqual(manifest["row_counts"]["memory_folders"],3)
            self.assertEqual(manifest["row_counts"]["memory_folder_items"],1)
            self.assertEqual(restore_bundle(root/"v3-backup",root/"v3-restored"),manifest)
            restored_env={**v3env,"MEMORY_DB_PATH":str(root/"v3-restored"/"memory.sqlite3"),
                          "AGENT_DB_PATH":str(root/"v3-restored"/"agent.sqlite3"),
                          "SESSION_DB_PATH":str(root/"restored-sessions.sqlite3")}
            with local_api(restored_env) as port:recovered=smoke_v3(port,"restored")
            self.assertEqual(before,recovered)
            self.assertEqual(fingerprint(v1),v1_original)
            self.assertEqual(fingerprint(v2),v2_original)
            self.assertEqual(MemoryStore.verify_backup(v1)["schema_version"],1)
            self.assertEqual(MemoryStore.verify_backup(v2)["schema_version"],2)
            self.assertEqual(MemoryStore.verify_backup(v3)["schema_version"],3)
            v3_original=fingerprint(v3)
            v4=root/"attachments.sqlite3"
            create_attachment_staging(v3,v4)
            self.assertEqual(fingerprint(v3),v3_original)
            v4env={**env,"MEMORY_DB_PATH":str(v4)}
            with local_api(v4env) as port:v4_before=smoke_v4(port,"before")
            with local_api(v4env) as port:v4_after=smoke_v4(port,"after")
            self.assertEqual(v4_before,v4_after)
            v4_manifest=export_bundle(v4,root/"v4-backup",None,root/"agent.sqlite3")
            self.assertEqual(v4_manifest["row_counts"]["memory_attachments"],2)
            self.assertEqual(v4_manifest["row_counts"]["memory_links"],2)
            self.assertEqual(v4_manifest["row_counts"]["memory_folders"],3)
            self.assertEqual(restore_bundle(root/"v4-backup",root/"v4-restored"),v4_manifest)
            restored_v4={**v4env,"MEMORY_DB_PATH":str(root/"v4-restored"/"memory.sqlite3"),
                          "AGENT_DB_PATH":str(root/"v4-restored"/"agent.sqlite3"),
                          "SESSION_DB_PATH":str(root/"v4-restored-sessions.sqlite3")}
            with local_api(restored_v4) as port:v4_recovered=smoke_v4(port,"restored")
            self.assertEqual(v4_before,v4_recovered)
            self.assertEqual(fingerprint(v1),v1_original)
            self.assertEqual(fingerprint(v2),v2_original)
            self.assertEqual(fingerprint(v3),v3_original)
            self.assertEqual(MemoryStore.verify_backup(v4)["schema_version"],4)
            # Extend the exact same synthetic v4 fixture through explicit AGENT
            # 0 -> 2 -> 3 snapshots, recreate and isolated restored boot.
            from agent.queue_controls import stage_queue_controls,stage_queue_dependencies
            from scripts.agent_control_release_smoke import refuse_legacy,smoke_agent
            from scripts.agent_interrupted_fixture import seed_interrupted
            a0=root/"agent.sqlite3";a2=root/"agent-v2.sqlite3";a3=root/"agent-v3.sqlite3"
            a0_before=fingerprint(a0);memory_before=fingerprint(v4)
            with local_api(v4env) as port:
                refuse_legacy(port)
                memory_only=smoke_v4(port,"after",include_agent=False)
                # Exercise the actual CLI entry point used by Docker, not only
                # imported functions. Both modes are read-only here.
                for flag,digest in (([],v4_before),(["--memory-only"],memory_only)):
                    result=subprocess.run([sys.executable,"-m","scripts.attachment_release_smoke",
                                           "--port",str(port),"--phase","after",*flag],
                                          cwd=REPO_ROOT,env=v4env,capture_output=True,text=True,timeout=30)
                    self.assertEqual(result.returncode,0,result.stderr)
                    label="K-01 v4 exact memory-only fixture digest: " if flag else "K-01 v4 exact fixture digest: "
                    self.assertIn(label+digest,result.stdout)
            self.assertEqual(fingerprint(a0),a0_before)
            stage_queue_controls(a0,a2)
            a2env={**v4env,"AGENT_DB_PATH":str(a2)}
            with local_api(a2env) as port:a2_before=smoke_agent(port,2,"before",expected_memory=memory_only)
            with local_api(a2env) as port:a2_after=smoke_agent(port,2,"after",expected_memory=memory_only)
            self.assertEqual(a2_before,a2_after)
            a2_manifest=export_bundle(v4,root/"agent2-backup",None,a2)
            self.assertEqual(a2_manifest["format_version"],3)
            self.assertEqual(a2_manifest["agent_schema_version"],2)
            self.assertEqual(a2_manifest["agent_controls"]["paused_count"],2)
            self.assertNotIn("agent_dependencies",a2_manifest)
            self.assertEqual(restore_bundle(root/"agent2-backup",root/"agent2-restored"),a2_manifest)
            a2_original=fingerprint(a2)
            a2restored={**a2env,"MEMORY_DB_PATH":str(root/"agent2-restored"/"memory.sqlite3"),
                        "AGENT_DB_PATH":str(root/"agent2-restored"/"agent.sqlite3"),
                        "SESSION_DB_PATH":str(root/"fresh-agent2-sessions.sqlite3")}
            with local_api(a2restored) as port:a2_recovered=smoke_agent(port,2,"restored",expected_memory=memory_only)
            self.assertEqual(a2_before,a2_recovered)
            self.assertEqual(fingerprint(a0),a0_before)
            self.assertEqual(fingerprint(a2),a2_original)
            self.assertEqual(fingerprint(v4),memory_before)
            stage_queue_dependencies(a2,a3)
            self.assertEqual(fingerprint(a2),a2_original)
            seed_interrupted(a3)
            a3env={**v4env,"AGENT_DB_PATH":str(a3)}
            with local_api(a3env) as port:a3_before=smoke_agent(port,3,"before",expected_memory=memory_only)
            with local_api(a3env) as port:a3_after=smoke_agent(port,3,"after",expected_memory=memory_only)
            self.assertEqual(a3_before,a3_after)
            a3_manifest=export_bundle(v4,root/"agent3-backup",None,a3)
            self.assertEqual(a3_manifest["format_version"],4)
            self.assertEqual(a3_manifest["agent_schema_version"],3)
            self.assertEqual(a3_manifest["agent_dependencies"],{"edge_count":3,"dependent_tasks":2,"queued_waiting":0,"queued_blocked":1})
            self.assertEqual(restore_bundle(root/"agent3-backup",root/"agent3-restored"),a3_manifest)
            a3_original=fingerprint(a3)
            a3restored={**a3env,"MEMORY_DB_PATH":str(root/"agent3-restored"/"memory.sqlite3"),
                        "AGENT_DB_PATH":str(root/"agent3-restored"/"agent.sqlite3"),
                        "SESSION_DB_PATH":str(root/"fresh-agent3-sessions.sqlite3")}
            with local_api(a3restored) as port:a3_recovered=smoke_agent(port,3,"restored",expected_memory=memory_only)
            self.assertEqual(a3_before,a3_recovered)
            self.assertEqual(fingerprint(a0),a0_before)
            self.assertEqual(fingerprint(a2),a2_original)
            self.assertEqual(fingerprint(a3),a3_original)
            self.assertEqual(fingerprint(v4),memory_before)

    def test_agent_smoke_waits_for_health_before_login(self):
        from scripts.agent_control_release_smoke import login
        with patch("scripts.agent_control_release_smoke.wait_healthy",side_effect=RuntimeError("not healthy")) as health, \
                patch("scripts.agent_control_release_smoke.expect_json") as http:
            with self.assertRaisesRegex(RuntimeError,"not healthy"):
                login(8000)
            health.assert_called_once_with(8000)
            http.assert_not_called()

    def test_attachment_cli_modes_and_agent_cli_refuse_invalid_combinations(self):
        from scripts import attachment_release_smoke as attachment
        from scripts import agent_control_release_smoke as agent
        with patch.object(attachment,"smoke_v4") as smoke, patch.object(attachment,"refuse_old") as refuse:
            with patch("sys.argv",["smoke","--port","8000","--phase","before"]):
                attachment.main()
            smoke.assert_called_once_with(8000,"before",include_agent=True)
            smoke.reset_mock()
            with patch("sys.argv",["smoke","--port","8000","--phase","after","--memory-only"]):
                attachment.main()
            smoke.assert_called_once_with(8000,"after",include_agent=False)
            smoke.reset_mock()
            for argv in (["--phase","before","--memory-only"],["--legacy","3","--memory-only"]):
                with patch("sys.argv",["smoke","--port","8000",*argv]),self.assertRaises(SystemExit):
                    attachment.main()
            smoke.assert_not_called();refuse.assert_not_called()
        with patch.object(agent,"smoke_agent") as smoke,patch.object(agent,"refuse_legacy") as refuse:
            with patch("sys.argv",["smoke","--port","8000","--version","3","--phase","restored"]):
                agent.main()
            smoke.assert_called_once_with(8000,3,"restored")
            with patch("sys.argv",["smoke","--port","8000","--version","0"]):
                agent.main()
            refuse.assert_called_once_with(8000)
            for argv in (["--version","2"],["--version","0","--phase","before"]):
                with patch("sys.argv",["smoke","--port","8000",*argv]),self.assertRaises(SystemExit):
                    agent.main()
