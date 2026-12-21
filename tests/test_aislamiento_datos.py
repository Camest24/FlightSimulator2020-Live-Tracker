"""Ni las pruebas ni tools/prueba_cabina.py pueden escribir en los guardados de verdad."""
import os
import subprocess
import sys

from server import permanencia

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_las_pruebas_no_usan_los_guardados_de_verdad(datos_temporales):
    assert permanencia.SAVES_DIR.startswith(str(datos_temporales))


def test_prueba_cabina_aisla_los_guardados(tmp_path):
    # En otro proceso: aislar_datos cambia rutas de módulo y no debe filtrarse al resto
    codigo = ("import sys; sys.path[:0] = ['.', 'tools']\n"
              "import prueba_cabina as p\n"
              "p.PRUEBA_DIR = sys.argv[1]\n"
              "p.aislar_datos()\n"
              "from server import permanencia\n"
              "print(permanencia.SAVES_DIR)")
    r = subprocess.run([sys.executable, "-c", codigo, str(tmp_path)], cwd=RAIZ,
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip().splitlines()[-1] == os.path.join(str(tmp_path), "saves")


def test_los_guardados_no_se_versionan():
    with open(os.path.join(RAIZ, ".gitignore"), encoding="utf-8") as f:
        assert "data/saves/" in f.read().split()
