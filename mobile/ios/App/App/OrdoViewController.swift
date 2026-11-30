// Capacitor-Ansicht von Ordo: meldet das eigene Plugin OrdoCore an (liegt in der App, nicht in node_modules).

import Capacitor
import UIKit

class OrdoViewController: CAPBridgeViewController {
    override open func capacitorDidLoad() {
        bridge?.registerPluginInstance(OrdoCorePlugin())
    }
}
