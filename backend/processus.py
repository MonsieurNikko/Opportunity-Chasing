"""Lancement et arrêt des sous-processus (outils Python et CLI d'IA) depuis la racine du dépôt.

Appelé par backend.reunion, backend.serveur et les adaptateurs de backend.ia.
Ne choisit ni quelle IA interroger ni comment interpréter les réponses métier."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time

from backend.chemins import PREVISION, RACINE
from backend.reglages import actuels
from backend.regles import extraire_json

WINDOWS = os.name == "nt"


if WINDOWS:
    import ctypes
    from ctypes import wintypes as w

    k32, ntdll = ctypes.WinDLL("kernel32", use_last_error=True), ctypes.WinDLL("ntdll")
    k32.CreateJobObjectW.argtypes, k32.CreateJobObjectW.restype = (w.LPVOID, w.LPCWSTR), w.HANDLE
    k32.SetInformationJobObject.argtypes = w.HANDLE, ctypes.c_int, w.LPVOID, w.DWORD
    k32.QueryInformationJobObject.argtypes = w.HANDLE, ctypes.c_int, w.LPVOID, w.DWORD, w.LPVOID
    k32.AssignProcessToJobObject.argtypes = w.HANDLE, w.HANDLE
    k32.TerminateJobObject.argtypes = w.HANDLE, w.UINT
    k32.CloseHandle.argtypes = (w.HANDLE,)
    ntdll.NtResumeProcess.argtypes, ntdll.NtResumeProcess.restype = (w.HANDLE,), ctypes.c_long
    SUSPENDU, FERMER_TUE, LIMITES, COMPTES = 0x4, 0x2000, 9, 1

    class Limites(ctypes.Structure):  # JOBOBJECT_EXTENDED_LIMIT_INFORMATION
        _fields_ = [("temps", ctypes.c_int64 * 2), ("drapeaux", w.DWORD), ("memoire", ctypes.c_size_t * 2), ("actifs", w.DWORD),
                    ("affinite", ctypes.c_size_t), ("priorite", w.DWORD * 2), ("es", ctypes.c_uint64 * 6), ("pics", ctypes.c_size_t * 4)]

    class Comptes(ctypes.Structure):  # JOBOBJECT_BASIC_ACCOUNTING_INFORMATION
        _fields_ = [("temps", ctypes.c_int64 * 4), ("defauts", w.DWORD), ("total", w.DWORD), ("actifs", w.DWORD), ("termines", w.DWORD)]


def ouvrir(cmd: list[str], **options) -> subprocess.Popen:
    """Lance un programme dans un groupe à lui, que `arreter` termine en entier.

    Sous Windows, le groupe meurt aussi quand ce Python-ci disparaît, même tué. Le programme naît suspendu :
    il entre dans le groupe avant de pouvoir en lancer d'autres."""
    if not WINDOWS:
        return subprocess.Popen(cmd, start_new_session=True, **options)
    job = k32.CreateJobObjectW(None, None)
    limites = Limites(drapeaux=FERMER_TUE)
    try:
        if not job or not k32.SetInformationJobObject(job, LIMITES, ctypes.byref(limites), ctypes.sizeof(limites)):
            raise ctypes.WinError(ctypes.get_last_error())
        p = subprocess.Popen(cmd, creationflags=subprocess.CREATE_NO_WINDOW | SUSPENDU, **options)
        if not k32.AssignProcessToJobObject(job, int(p._handle)) or ntdll.NtResumeProcess(int(p._handle)):
            p.kill()
            raise OSError("programme impossible à surveiller")
    except BaseException:
        if job:
            k32.CloseHandle(job)
        raise
    p.job = job
    return p


def arreter(p: subprocess.Popen, delai: float = 5) -> bool:
    """Arrête un programme lancé par `ouvrir` et tous ceux qu'il a lancés. Faux s'il en reste après le délai."""
    if not WINDOWS:
        try:
            os.killpg(p.pid, 9)
        except ProcessLookupError:
            pass
    elif p.job:
        k32.TerminateJobObject(p.job, 1)
        comptes, fin = Comptes(actifs=1), time.monotonic() + delai
        while k32.QueryInformationJobObject(p.job, COMPTES, ctypes.byref(comptes), ctypes.sizeof(comptes), None) and comptes.actifs:
            if time.monotonic() > fin:
                return False
            time.sleep(.01)
        k32.CloseHandle(p.job)
        p.job = None
    try:
        p.wait(delai)
    except subprocess.TimeoutExpired:
        return False
    return True


class EchecCommande(RuntimeError):
    def __init__(self, raison, sortie):
        super().__init__(raison)
        self.sortie = sortie  # peut contenir le décompte des tokens même en cas d'échec


def executer(cmd: list[str], entree: str = "", *, delai: int, outil: bool = False, cwd=RACINE) -> str:
    # Une IA lancée depuis une session Claude ne doit pas se croire dans cette session.
    env = {k: v for k, v in os.environ.items()
           if k != "CLAUDECODE" and (not k.startswith("CLAUDE_CODE_") or k == "CLAUDE_CODE_OAUTH_TOKEN")}
    env["PYTHONUTF8"] = "1"
    p = ouvrir(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=cwd, env=env,
               text=True, encoding="utf-8", errors="replace")
    try:
        sortie, erreurs = p.communicate(entree, timeout=delai)
    except subprocess.TimeoutExpired:
        raise RuntimeError(f"pas de réponse après {delai} s") from None
    finally:
        arreter(p)
    if p.returncode == 75:
        raise EchecCommande("quota épuisé", sortie)
    if p.returncode:
        if outil and p.returncode == 1 and sortie.strip():
            verifier_outil(sortie)
        try:  # Claude écrit la cause de sa panne dans sa réponse
            raison = str(extraire_json(sortie, "result")["result"])[:200]
        except RuntimeError:
            raison = ""
        raise EchecCommande(raison or (erreurs.strip().splitlines() or [f"code {p.returncode}"])[-1][:200], sortie)
    return sortie


def verifier_outil(sortie: str) -> dict:
    d = extraire_json(sortie, "ok")
    if not d["ok"]:
        raise RuntimeError(str(d.get("erreur", "échec"))[:200])
    return d


def script(nom: str, *args: str) -> dict:
    outil = nom.removesuffix(".py")
    if outil == "prevision":
        cmd = [shutil.which("uv") or "uv", "run", "--script", str(PREVISION), *args]
    else:
        cmd = [sys.executable, "-m", f"backend.outils.{outil}", *args]
    return verifier_outil(executer(cmd, delai=actuels().delai_outils, outil=True))
