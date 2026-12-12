"""Record independently checked progress and retain earlier modeling limitations."""
from __future__ import annotations
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
import sqlite3
from ac_emulate_loader_init import OUT


def read(path):
    return json.loads((OUT / path).read_text(encoding="utf-8"))


def main():
    path = OUT / "analysis-progress-20261029.json"
    progress = read(path.name)
    strict = read("emulated-loader-jni-classes-verified/result.json")
    context = read("emulated-app-context-complete/result.json")
    cipher = read("runtime-metadata-cipher-verification.json")
    metadata = read("current-version-metadata-index/validation.json")
    mapped_path = OUT / "current-version-metadata-index/mapped-resource-methods.json"
    mapped = read(str(mapped_path.relative_to(OUT))) if mapped_path.exists() else {}
    resource_path = OUT / "current-version-metadata-index/resource-native-evidence.json"
    resource = read(str(resource_path.relative_to(OUT))) if resource_path.exists() else {}
    completed = progress["completed"]
    if "historical_overpermissive_jni" not in progress:
        progress["historical_overpermissive_jni"] = {"native_registrations": completed["native_registrations"],
            "registration_owners": completed["registration_owners"],
            "correction": "An early FindClass model admitted absent SecureApplication classes. This was corrected using all shipped class definitions; historical native image and metadata probe retain their synthetic-environment scope."}
    completed["native_registrations"] = len(strict["jni_methods"])
    completed["registration_owners"] = dict(Counter(m["owner"]["name"] for m in strict["jni_methods"]))
    completed["application_context_binding_returned"] = context["stop_reason"] == "entry returned"
    completed["application_context_state"] = "emulated-app-context-complete/constructor.checkpoint.private.pkl.gz"
    completed["runtime_dex_verified_and_loaded"] = {"bytes": 312, "class": "com/inca/security/AppGuard/xClass",
                                                    "sha256": "0065ae08cee2c8661c41034295a9d3307186b9d1538bf2647a74e13904616f41"}
    completed["metadata_decoded"] = True
    completed["metadata_cipher"] = "AES-128-ECB followed by LZ4 block decompression"
    completed["metadata_native_decrypted_prefix_verified_bytes"] = cipher["matches"][0]["native_plaintext_prefix_bytes"]
    completed["decoded_metadata"] = {"path": "emulated-metadata-loader/global-metadata.decoded.dat",
        "bytes": 20927380, "version": 31, "sha256": metadata["source_sha256"]}
    completed["metadata_declaration_counts"] = metadata["counts"]
    completed["metadata_validation"] = metadata["validation"]
    completed["native_method_addresses_mapped"] = mapped.get("methods_with_native_address", 0)
    if resource:
        completed["csharp_declaration_export"] = resource["full_declaration_export"]
        completed["dummy_dll_count"] = resource["dummy_dll_count"]
        completed["resource_native_direct_calls_verified"] = [
            "FishingUserInfo cash accessors load field +0x38 and call its wrapper accessors.",
            "UserInfo.SetItemCount calls UserInfo.GetItem, FishingItem.get_m_nCount and FishingItem.set_m_nCount."]
        completed["resource_declaration_excerpt"] = "current-version-metadata-index/resource-model-declarations.cs"
    actual_path = OUT / "lab-runtime-capture-20261029/actual-vs-offline-validation.json"
    if actual_path.exists():
        actual = read(str(actual_path.relative_to(OUT)))
        if not actual["all_cross_checks_passed"]:
            raise ValueError("Actual runtime validation must pass before recording it")
        completed["actual_runtime_capture"] = {
            "emulator": "Existing AceFishing-Lab, LDPlayer index 1",
            "installed_apk_sha256": "63292d3b68df60f66aefec11878e7f73efc2006af310c49be8b5cc4faf80c972",
            "agent_injected_for_capture": False,
            "native_image_bytes": 110354432,
            "metadata_bytes": 20927380,
            "metadata_exact_match_with_offline_decoding": actual["metadata_exact_byte_match"],
            "metadata_sha256": actual["metadata_sha256"],
            "native_method_prefixes_checked": actual["method_prefixes"]["unique_native_entries"],
            "native_method_prefixes_matching": actual["method_prefixes"]["exact_matches"],
            "focused_resource_function_extents_checked": len(actual["focused_resource_function_extents"]),
            "main_game_function_slots_checked": actual["main_codegen_module"]["metadata_method_rows_checked"],
            "main_game_address_disagreements": len(actual["main_codegen_module"]["rva_disagreements"]),
            "validation_report": "lab-runtime-capture-20261029/actual-vs-offline-validation.json"}
        generic = read("current-version-metadata-index/generic-method-mapping.json")
        completed["additional_generic_native_addresses"] = generic["new_addresses_beyond_direct_modules"]
        proofs = {}
        for name in ["native-item-serializer-proof", "native-inventory-reply-proof", "native-inventory-sync-proof"]:
            proof = read("current-version-metadata-index/" + name + ".json")
            if not proof["all_passed"]:
                raise ValueError("A native fixture proof has not passed: " + name)
            proofs[name] = {"all_passed": True, "cases": len(proof["cases"])}
        completed["native_resource_fixture_proofs"] = proofs
        progress["emulator_configuration_modified"] = {"index": 1, "name": "AceFishing-Lab", "root_enabled": True,
            "config_backup": ".cache/emulator-analysis/leidian1.before-root.private.config"}
        trials = []
        for label in ["environment", "both"]:
            trial_path = OUT / ("lab-runtime-capture-20261029/startup-patch-" + label + ".json")
            if trial_path.exists():
                trial = read(str(trial_path.relative_to(OUT)))
                trials.append({"plan": label, "instruction_spans_readback_verified": len(trial["patched"]),
                               "apk_modified": trial["apk_modified"], "save_modified": trial["save_modified"],
                               "visual_observation": trial.get("visual_observation"),
                               "execution_effect_verified": trial.get("execution_effect_verified", False),
                               "report": str(trial_path.relative_to(OUT))})
        completed["transient_emulator_startup_trials"] = trials
        progress["playable_modified_game_verified"] = False
        scan_path = OUT / "lab-runtime-capture-20261029/runtime-dex/anonymous-dex-scan.json"
        if scan_path.exists():
            scan = read(str(scan_path.relative_to(OUT)))
            completed["hidden_runtime_code_search"] = {"scan_bytes": scan.get("scanned_bytes"),
                "class_descriptor_references_found": len(scan.get("protection_class_descriptor_hits", [])),
                "complete_protection_dex_recovered": False,
                "temporary_heap_bundle_removed": scan.get("temporary_memory_bundle_removed"),
                "report": str(scan_path.relative_to(OUT))}
    progress["updated_utc"] = datetime.now(timezone.utc).isoformat()
    progress["metadata_decoded"] = True
    progress["limitations"] = [
        "Offline synthetic execution results have explicit managed API boundaries. They are now cross-checked against a real original-game emulator memory capture. The phone and original APK were not modified.",
        "C# names, fields and method declarations are recovered. Original C# method bodies and a working resource modification are not recovered.",
        "The earlier native game image and metadata-loading probe started from the historical 51-registration VM. The metadata now also matches the actual game process byte-for-byte; 266,670 native method prefixes and 11 focused function extents match that real process.",
        "Native AES emulation stopped on an unmapped table read after resuming; the cause is not established. Standard AES-128-ECB reproduced all 6,633,248 completed native output bytes and decoded the remainder. Full metadata structure checks passed.",
        "Offline bootstrap modeling still stops at classes absent from shipped DEX. Separately, the real emulator reaches Unity LoadingScene and the game's environment restriction dialog; a playable session is not yet verified.",
        "An old syscall-26 branch incorrectly labeled inotify_init1 as ioctl; corrected to inotify_init1/29 ioctl for future runs. Historical checkpoints are not retroactively validated by that correction.",
        "The selected virtual descriptor limit, empty device-feature list and system class path are explicit offline models; pending watchdogs/child process were not fully executed.",
        "Official dumper declarations and placeholder DLL generation completed. Its optional struct exporter failed; that exporter was skipped. The normalized analysis ELF models runtime type handles and is not a device dump.",
        "Ghidra still tail-merges some neighboring/exception code despite bounded method entries. Direct native disassembly and exact metadata branch-target joins are the evidence for the focused resource methods; large decompiled getter bodies are not treated as original C# code.",
        "The original emulator shows environment restriction code 00000032. Frida injection triggers a separate explicit Frida detection. Direct no-injection capture succeeds. Resource grants, server acceptance and a usable modified APK remain unverified."
    ]
    if completed.get("transient_emulator_startup_trials"):
        progress["limitations"].append("Two process-local startup trials verified instruction writes by readback but both still displayed code 00000032. Execution under the emulator's ARM translation cache and bypass success are not proven. Original APK and save files were not patched.")
    progress["next_steps"] = [
        "Trace protection enforcement before the Unity callbacks: both existing startup instruction trials still show code 00000032.",
        "Follow the observed AppGuardEngine references and identify its code-loading path; descriptor references alone are not recovered class definitions.",
        "Connect the verified native inventory insertion/update path to a concrete local acquisition flow and validate it in the original client."
    ]
    progress["evidence"] = ["runtime-metadata-cipher-verification.json", "current-version-metadata-index/validation.json",
        "current-version-metadata-index/metadata.sqlite", "current-version-metadata-index/codegen-module-discovery.json",
        "current-version-metadata-index/mapped-resource-methods.json", "current-version-metadata-index/resource-native-evidence.json",
        "current-version-dump-runtime-layout/dumper.log", "current-version-metadata-index/runtime-layout-normalization.json",
        "current-version-metadata-index/generic-method-mapping.json", "current-version-metadata-index/protocol-message-index.json",
        "current-version-metadata-index/annotated-buyitem-flow.json", "current-version-metadata-index/native-item-serializer-proof.json",
        "current-version-metadata-index/native-inventory-reply-proof.json", "current-version-metadata-index/native-inventory-sync-proof.json",
        "lab-runtime-capture-20261029/capture-validation.json", "lab-runtime-capture-20261029/actual-vs-offline-validation.json"]
    progress["evidence"].extend(t["report"] for t in completed.get("transient_emulator_startup_trials", []))
    for url in ["https://github.com/Perfare/Il2CppDumper/blob/master/Il2CppDumper/Il2Cpp/MetadataClass.cs",
                "https://android.googlesource.com/platform/libcore/+/refs/heads/master/dalvik/src/main/java/dalvik/system/DexPathList.java"]:
        if not any(r["url"] == url for r in progress["primary_references"]):
            progress["primary_references"].append({"url": url, "use": "Source-backed metadata layouts or Android runtime object structure."})
    from ac_record_environment_milestone import integrate
    progress = integrate(progress)
    path.write_text(json.dumps(progress, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"metadata_decoded": True, "counts": metadata["counts"], "native_method_addresses_mapped": completed["native_method_addresses_mapped"]}))


if __name__ == "__main__":
    main()
