import unittest
import sys
from pathlib import Path

# Asegurar que el directorio raíz está en el path para poder importar 'software'
sys.path.append(str(Path(__file__).resolve().parent.parent.parent))

from software.daq_core.config_loader import ConfigLoader

class TestConfigLoader(unittest.TestCase):
    def setUp(self):
        """Prepara el entorno antes de cada prueba."""
        # Apunta al archivo YAML real que creamos en el Paso 1
        self.config_path = "software/sensors_config.yaml"

    def test_load_and_validate_success(self):
        """Verifica que el YAML oficial se cargue y valide sin errores."""
        loader = ConfigLoader(config_path=self.config_path)
        
        # Si el YAML tiene errores, esto lanzará una excepción y la prueba fallará
        loader.load_and_validate()
        
        # Validaciones de integridad sobre los datos cargados
        self.assertEqual(loader.device_name, "Dev1", "El device_name no coincide.")
        self.assertEqual(loader.sampling_rate_hz, 100, "El sampling_rate_hz no coincide.")
        self.assertEqual(len(loader.channels), 14, "No se cargaron los 14 canales configurados.")
        channel = next(channel for channel in loader.channels if channel.id == "CH01")
        self.assertAlmostEqual(channel.amplifier_gain, 266.55739251719604)
        self.assertEqual(channel.amplifier_gain_nominal, 251.0)
        self.assertAlmostEqual(channel.amplifier_offset_v, -0.034958220045393146)
        
        print("\n[+] ConfigLoader interpretó correctamente los 14 canales del YAML.")

if __name__ == "__main__":
    unittest.main()