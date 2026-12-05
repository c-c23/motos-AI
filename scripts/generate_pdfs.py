"""
scripts/generate_pdfs.py
------------------------
Genera y mejora los documentos PDF comerciales en C:\\motos-ai-leads\\pfd
alineados 100% con el catálogo oficial (SKU-001 a SKU-024) y la red de sedes (PV-001 a PV-015).

Archivos generados:
  - pfd/fichas_tecnicas_motos.pdf (mejorado: sin recorte de columnas, cruce exacto SKU-001..SKU-024 + fichas comerciales)
  - pfd/sedes_y_faq_comercial.pdf (nuevo: sedes PV-001..PV-015, test drive, separación y manejo de objeciones)
"""

from __future__ import annotations
import csv
import os
import sys
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT, TA_CENTER
from reportlab.lib.pagesizes import letter, landscape
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import inch
from reportlab.platypus import (
    SimpleDocTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
    PageBreak,
)

ROOT_DIR = Path(__file__).resolve().parent.parent
PDF_DIR = ROOT_DIR / "pfd"
CATALOGO_CSV = ROOT_DIR / "archivosreales" / "catalogo_motos.csv"

# Especificaciones técnicas reales de referencia por SKU (SKU-001 .. SKU-024 de catalogo_motos.csv)
SPECS_POR_SKU: dict[str, dict] = {
    "SKU-001": {
        "potencia": "8.4 HP @ 7,000 rpm",
        "torque": "9.65 Nm @ 5,000 rpm",
        "consumo": "190 km/gal",
        "tanque": "2.66 gal (10.1 L)",
        "frenos": "Disco del. / Tambor tras.",
        "asiento": "789 mm",
        "peso": "117 kg",
        "colores": "Rojo, Negro, Blanco",
        "garantia": "24 meses o 30,000 km",
        "perfil": "Mensajería, trabajo diario y primer vehículo urbano confiable.",
        "argumento": "Respaldo Honda, bajo consumo y mantenimiento económico con intervalos amplios.",
        "alternativas": "SKU-012 (Bajaj Discover 125) o SKU-013 (Suzuki GN 125).",
    },
    "SKU-002": {
        "potencia": "12.8 HP @ 7,750 rpm",
        "torque": "12.1 Nm @ 6,500 rpm",
        "consumo": "135 km/gal",
        "tanque": "3.17 gal (12 L)",
        "frenos": "Disco del. / Tambor tras.",
        "asiento": "825 mm",
        "peso": "129 kg",
        "colores": "Rojo, Blanco, Negro",
        "garantia": "24 meses o 30,000 km",
        "perfil": "Uso mixto ciudad-campo, vías destapadas y topografía montañosa.",
        "argumento": "Suspensión de largo recorrido, alta reventa y robustez en trocha suave.",
        "alternativas": "SKU-019 (AKT TTR 200) o SKU-023 (Hero Xpulse 200).",
    },
    "SKU-003": {
        "potencia": "16.6 HP @ 8,500 rpm",
        "torque": "16.3 Nm @ 7,000 rpm",
        "consumo": "130 km/gal",
        "tanque": "3.17 gal (12 L)",
        "frenos": "ABS Monocanal / Disco tras.",
        "asiento": "771 mm",
        "peso": "142 kg",
        "colores": "Rojo Racing, Negro Mate, Azul",
        "garantia": "24 meses o 30,000 km",
        "perfil": "Motociclista urbano deportivo que busca estética streetfighter e iluminación LED.",
        "argumento": "Horquilla invertida, inyección electrónica PGM-FI y frenos ABS delanteros.",
        "alternativas": "SKU-010 (Bajaj Pulsar RS 200) o SKU-014 (Suzuki Gixxer 150).",
    },
    "SKU-004": {
        "potencia": "7.9 HP @ 7,000 rpm",
        "torque": "8.9 Nm @ 5,500 rpm",
        "consumo": "175 km/gal",
        "tanque": "0.92 gal (3.5 L)",
        "frenos": "CBS (Tambor / Tambor)",
        "asiento": "765 mm",
        "peso": "101 kg",
        "colores": "Negro, Rojo, Verde Limón, Blanco",
        "garantia": "24 meses o 30,000 km",
        "perfil": "Principiantes, universitarios y trayectos urbanos cortos sin cambios.",
        "argumento": "Transmisión automática CVT ultra liviana, baúl central y conducción muy ágil.",
        "alternativas": "SKU-005 (Honda Dio 110) o SKU-024 (Hero Dash 110).",
    },
    "SKU-005": {
        "potencia": "7.8 HP @ 8,000 rpm",
        "torque": "8.9 Nm @ 5,500 rpm",
        "consumo": "170 km/gal",
        "tanque": "1.40 gal (5.3 L)",
        "frenos": "CBS (Tambor / Tambor)",
        "asiento": "765 mm",
        "peso": "105 kg",
        "colores": "Azul, Rojo, Blanco, Gris",
        "garantia": "24 meses o 30,000 km",
        "perfil": "Movilidad diaria automática en ciudad con bajo costo operativo.",
        "argumento": "Frenado combinado CBS, piso plano para comodidad y excelente economía.",
        "alternativas": "SKU-004 (Honda Navi) o SKU-016 (Suzuki Best 125).",
    },
    "SKU-006": {
        "potencia": "25.4 HP @ 7,500 rpm",
        "torque": "27.1 Nm @ 6,000 rpm",
        "consumo": "105 km/gal",
        "tanque": "3.64 gal (13.8 L)",
        "frenos": "ABS Doble Canal (Disco / Disco)",
        "asiento": "860 mm",
        "peso": "153 kg",
        "colores": "Rojo Rally, Gris Mate, Azul",
        "garantia": "24 meses o 30,000 km",
        "perfil": "Aventureros y viajeros de carretera o trocha exigente.",
        "argumento": "ABS doble canal desconectable/seguro, gran torque en bajas y suspensión Pro-Link.",
        "alternativas": "SKU-015 (Suzuki V-Strom 250) o SKU-023 (Hero Xpulse 200).",
    },
    "SKU-007": {
        "potencia": "7.7 HP @ 7,500 rpm",
        "torque": "8.24 Nm @ 5,500 rpm",
        "consumo": "240 km/gal",
        "tanque": "2.77 gal (10.5 L)",
        "frenos": "Tambor / Tambor",
        "asiento": "795 mm",
        "peso": "108 kg",
        "colores": "Negro Nebulosa, Rojo, Azul",
        "garantia": "12 meses o 20,000 km",
        "perfil": "Flotas de mensajería, domicilios intensivos y trabajo pesado en ciudad o vereda.",
        "argumento": "Referente nacional en rendimiento de combustible (hasta 240 km/gal) y repuestos económicos.",
        "alternativas": "SKU-021 (Hero Eco Deluxe 100) o SKU-017 (AKT NKD 125).",
    },
    "SKU-008": {
        "potencia": "12.0 HP @ 8,500 rpm",
        "torque": "11.0 Nm @ 7,000 rpm",
        "consumo": "155 km/gal",
        "tanque": "3.17 gal (12 L)",
        "frenos": "CBS (Disco / Tambor)",
        "asiento": "805 mm",
        "peso": "144 kg",
        "colores": "Negro, Azul, Rojo, Naranja",
        "garantia": "12 meses o 20,000 km",
        "perfil": "Jóvenes que buscan estética sport Naked en cilindrada 125 sin pagar SOAT >200cc.",
        "argumento": "Chasis perimetral de gama superior, gran presencia visual y precio competitivo.",
        "alternativas": "SKU-009 (Bajaj Pulsar NS 160) o SKU-020 (AKT Evo RS 150).",
    },
    "SKU-009": {
        "potencia": "15.2 HP @ 8,500 rpm",
        "torque": "14.6 Nm @ 6,500 rpm",
        "consumo": "145 km/gal",
        "tanque": "3.17 gal (12 L)",
        "frenos": "ABS Monocanal / Disco tras.",
        "asiento": "805 mm",
        "peso": "151 kg",
        "colores": "Negro, Rojo, Blanco, Gris",
        "garantia": "12 meses o 20,000 km",
        "perfil": "Uso urbano diario con potencia extra para adelantamientos y salidas en carretera.",
        "argumento": "Motor 4 válvulas DTS-i, frenos ABS delanteros y alta liquidez en el mercado usado.",
        "alternativas": "SKU-022 (Hero Hunk 160R) o SKU-014 (Suzuki Gixxer 150).",
    },
    "SKU-010": {
        "potencia": "24.1 HP @ 9,750 rpm",
        "torque": "18.6 Nm @ 8,000 rpm",
        "consumo": "120 km/gal",
        "tanque": "3.43 gal (13 L)",
        "frenos": "ABS Monocanal / Disco tras.",
        "asiento": "810 mm",
        "peso": "166 kg",
        "colores": "Negro Grafito, Rojo Racing, Blanco",
        "garantia": "12 meses o 20,000 km",
        "perfil": "Entusiastas de motos deportivas carenadas para autopista y fines de semana.",
        "argumento": "Carenado aerodinámico completo, refrigeración líquida y 6 velocidades.",
        "alternativas": "SKU-003 (Honda CB 190R) o SKU-011 (Bajaj Dominar 400).",
    },
    "SKU-011": {
        "potencia": "39.4 HP @ 8,800 rpm",
        "torque": "35.0 Nm @ 6,500 rpm",
        "consumo": "95 km/gal",
        "tanque": "3.43 gal (13 L)",
        "frenos": "ABS Doble Canal (320mm / 230mm)",
        "asiento": "800 mm",
        "peso": "193 kg",
        "colores": "Verde Aurora, Negro Savanna",
        "garantia": "12 meses o 20,000 km",
        "perfil": "Motoviajeros de ruta larga y touring en carretera nacional.",
        "argumento": "Horquilla invertida, slipper clutch, iluminación full LED y accesorios touring de serie.",
        "alternativas": "SKU-015 (Suzuki V-Strom 250) o SKU-006 (Honda XRE 300).",
    },
    "SKU-012": {
        "potencia": "10.8 HP @ 7,500 rpm",
        "torque": "11.0 Nm @ 5,500 rpm",
        "consumo": "195 km/gal",
        "tanque": "2.64 gal (10 L)",
        "frenos": "Disco del. / Tambor tras.",
        "asiento": "800 mm",
        "peso": "121 kg",
        "colores": "Negro, Azul, Rojo",
        "garantia": "12 meses o 20,000 km",
        "perfil": "Trabajadores y usuarios diarios que buscan comodidad de suspensión sobre 100cc.",
        "argumento": "Caja de 5 velocidades, suspensión trasera Nitrox y gran rendimiento de gasolina.",
        "alternativas": "SKU-001 (Honda CB 125F Twister) o SKU-013 (Suzuki GN 125).",
    },
    "SKU-013": {
        "potencia": "12.5 HP @ 9,000 rpm",
        "torque": "9.2 Nm @ 7,000 rpm",
        "consumo": "165 km/gal",
        "tanque": "2.72 gal (10.3 L)",
        "frenos": "Disco del. / Tambor tras.",
        "asiento": "745 mm",
        "peso": "107 kg",
        "colores": "Negro, Rojo, Gris",
        "garantia": "12 meses o 20,000 km",
        "perfil": "Usuarios de cualquier estatura que valoran postura relajada, durabilidad y estilo clásico.",
        "argumento": "Asiento bajo (745 mm) muy cómodo, mecánica probada Suzuki y excelente durabilidad.",
        "alternativas": "SKU-001 (Honda CB 125F Twister) o SKU-017 (AKT NKD 125).",
    },
    "SKU-014": {
        "potencia": "13.6 HP @ 8,000 rpm",
        "torque": "13.8 Nm @ 6,000 rpm",
        "consumo": "155 km/gal",
        "tanque": "3.17 gal (12 L)",
        "frenos": "ABS Monocanal / Disco tras.",
        "asiento": "795 mm",
        "peso": "141 kg",
        "colores": "Azul MotoGP, Negro, Plata",
        "garantia": "12 meses o 20,000 km",
        "perfil": "Usuarios deportivos urbanos que priorizan estabilidad en curva y calidad japonesa.",
        "argumento": "Inyección electrónica SEP de bajo consumo, tablero digital y ABS delantero.",
        "alternativas": "SKU-009 (Bajaj Pulsar NS 160) o SKU-022 (Hero Hunk 160R).",
    },
    "SKU-015": {
        "potencia": "26.1 HP @ 9,300 rpm",
        "torque": "22.2 Nm @ 7,300 rpm",
        "consumo": "115 km/gal",
        "tanque": "3.17 gal (12 L)",
        "frenos": "ABS Doble Canal (Disco / Disco)",
        "asiento": "835 mm",
        "peso": "167 kg",
        "colores": "Amarillo Champion, Naranja, Negro",
        "garantia": "12 meses o 20,000 km",
        "perfil": "Viajeros sport-adventure que combinan pavimento con vías secundarias.",
        "argumento": "Posición erguida, parabrisas alto, puerto USB de serie y ABS doble canal.",
        "alternativas": "SKU-006 (Honda XRE 300) o SKU-011 (Bajaj Dominar 400).",
    },
    "SKU-016": {
        "potencia": "9.3 HP @ 7,500 rpm",
        "torque": "10.0 Nm @ 5,500 rpm",
        "consumo": "175 km/gal",
        "tanque": "1.22 gal (4.6 L)",
        "frenos": "Disco del. / Tambor tras.",
        "asiento": "770 mm",
        "peso": "101 kg",
        "colores": "Negro, Azul, Rojo",
        "garantia": "12 meses o 20,000 km",
        "perfil": "Movilidad urbana ágil semiautomática con bajo mantenimiento.",
        "argumento": "Muy liviana (101 kg), baúl bajo el asiento y embrague semiautomático fácil de manejar.",
        "alternativas": "SKU-005 (Honda Dio 110) o SKU-024 (Hero Dash 110).",
    },
    "SKU-017": {
        "potencia": "10.34 HP @ 8,000 rpm",
        "torque": "9.3 Nm @ 7,000 rpm",
        "consumo": "160 km/gal",
        "tanque": "2.64 gal (10 L)",
        "frenos": "Disco del. / Tambor tras.",
        "asiento": "790 mm",
        "peso": "94.5 kg",
        "colores": "Negro Mate, Blanco, Rojo",
        "garantia": "15 meses o 20,000 km",
        "perfil": "Primer vehículo, mensajería y clientes sensibles al precio con cuota baja.",
        "argumento": "La moto de trabajo más vendida por su bajo precio ($5.290.000) y repuestos masivos.",
        "alternativas": "SKU-007 (Bajaj Boxer CT 100) o SKU-021 (Hero Eco Deluxe 100).",
    },
    "SKU-018": {
        "potencia": "8.7 HP @ 7,500 rpm",
        "torque": "8.6 Nm @ 6,000 rpm",
        "consumo": "155 km/gal",
        "tanque": "1.58 gal (6.0 L)",
        "frenos": "CBS (Disco / Tambor)",
        "asiento": "780 mm",
        "peso": "106 kg",
        "colores": "Gris, Negro Mate, Blanco",
        "garantia": "15 meses o 20,000 km",
        "perfil": "Movilidad urbana económica con arranque eléctrico y practicidad diaria.",
        "argumento": "Precio accesible, tablero digital y mantenimiento sencillo en red AKT.",
        "alternativas": "SKU-024 (Hero Dash 110) o SKU-017 (AKT NKD 125).",
    },
    "SKU-019": {
        "potencia": "16.5 HP @ 8,500 rpm",
        "torque": "15.5 Nm @ 6,500 rpm",
        "consumo": "120 km/gal",
        "tanque": "2.90 gal (11 L)",
        "frenos": "Disco del. / Disco tras.",
        "asiento": "840 mm",
        "peso": "131 kg",
        "colores": "Blanco/Rojo, Negro/Verde",
        "garantia": "15 meses o 20,000 km",
        "perfil": "Uso rural y doble propósito con el mejor costo-beneficio en 200cc.",
        "argumento": "Doble freno de disco, caja de 6 velocidades y precio por debajo de $10M.",
        "alternativas": "SKU-002 (Honda XR 150L) o SKU-023 (Hero Xpulse 200).",
    },
    "SKU-020": {
        "potencia": "11.5 HP @ 8,000 rpm",
        "torque": "11.2 Nm @ 6,500 rpm",
        "consumo": "145 km/gal",
        "tanque": "3.17 gal (12 L)",
        "frenos": "Disco del. / Tambor tras.",
        "asiento": "785 mm",
        "peso": "124 kg",
        "colores": "Negro, Azul, Rojo",
        "garantia": "15 meses o 20,000 km",
        "perfil": "Estética deportiva urbana con presupuesto contenido ($7.190.000).",
        "argumento": "Cuota mensual muy baja y diseño street deportivo para uso diario.",
        "alternativas": "SKU-008 (Bajaj Pulsar NS 125) o SKU-022 (Hero Hunk 160R).",
    },
    "SKU-021": {
        "potencia": "8.2 HP @ 8,000 rpm",
        "torque": "8.05 Nm @ 5,000 rpm",
        "consumo": "235 km/gal",
        "tanque": "2.51 gal (9.5 L)",
        "frenos": "Tambor / Tambor",
        "asiento": "790 mm",
        "peso": "110 kg",
        "colores": "Negro/Rojo, Negro/Azul",
        "garantia": "48 meses o 50,000 km",
        "perfil": "Trabajo diario con el precio de entrada más bajo del catálogo ($4.990.000).",
        "argumento": "Garantía extendida Hero de 4 años o 50,000 km y tecnología i3S de ahorro.",
        "alternativas": "SKU-007 (Bajaj Boxer CT 100) o SKU-017 (AKT NKD 125).",
    },
    "SKU-022": {
        "potencia": "15.0 HP @ 8,500 rpm",
        "torque": "14.0 Nm @ 6,500 rpm",
        "consumo": "145 km/gal",
        "tanque": "3.17 gal (12 L)",
        "frenos": "ABS Monocanal / Disco tras.",
        "asiento": "790 mm",
        "peso": "139.5 kg",
        "colores": "Blanco Perla, Negro Mate, Azul",
        "garantia": "48 meses o 50,000 km",
        "perfil": "Moto urbana deportiva 160cc con seguridad ABS y gran respaldo de garantía.",
        "argumento": "Inyección electrónica, ABS delantero, iluminación full LED y 4 años de garantía.",
        "alternativas": "SKU-009 (Bajaj Pulsar NS 160) o SKU-014 (Suzuki Gixxer 150).",
    },
    "SKU-023": {
        "potencia": "18.9 HP @ 8,500 rpm",
        "torque": "17.35 Nm @ 6,500 rpm",
        "consumo": "125 km/gal",
        "tanque": "3.43 gal (13 L)",
        "frenos": "ABS Monocanal / Disco tras.",
        "asiento": "825 mm",
        "peso": "158 kg",
        "colores": "Blanco/Azul Rally, Negro, Rojo",
        "garantia": "48 meses o 50,000 km",
        "perfil": "Aventura, trocha y carretera secundaria con navegación Bluetooth Turn-by-Turn.",
        "argumento": "Motor 4 válvulas, refrigeración por aceite, ABS y tablero conectado.",
        "alternativas": "SKU-002 (Honda XR 150L) o SKU-019 (AKT TTR 200).",
    },
    "SKU-024": {
        "potencia": "8.0 HP @ 7,500 rpm",
        "torque": "8.7 Nm @ 5,500 rpm",
        "consumo": "170 km/gal",
        "tanque": "1.45 gal (5.5 L)",
        "frenos": "IBS (Tambor / Tambor)",
        "asiento": "775 mm",
        "peso": "114 kg",
        "colores": "Gris Mate, Rojo, Azul",
        "garantia": "48 meses o 50,000 km",
        "perfil": "Scooter urbana económica y automática para trayectos diarios.",
        "argumento": "Frenado integrado IBS, cargador USB, toma externa de gasolina y 4 años de garantía.",
        "alternativas": "SKU-005 (Honda Dio 110) o SKU-016 (Suzuki Best 125).",
    },
}

SEDES_DATA = [
    ("PV-001", "EMP-01", "Motos Andinas", "Motos Andinas Pereira", "Pereira", "Av. 30 de Agosto # 42-18", "Lun-Sáb 8:00am-6:00pm | Dom 9:00am-1:00pm", "Sí (100cc-250cc)", "Sí"),
    ("PV-002", "EMP-01", "Motos Andinas", "Motos Andinas Armenia", "Armenia", "Carrera 14 # 19-45 Norte", "Lun-Sáb 8:00am-6:00pm | Dom Cerrado", "Sí (110cc-200cc)", "Sí"),
    ("PV-003", "EMP-02", "MotoRisaralda", "MotoRisaralda Dosquebradas", "Dosquebradas", "Av. Simón Bolívar # 28-10", "Lun-Sáb 8:00am-6:30pm | Dom 9:00am-2:00pm", "Sí (Todas las gamas)", "Sí"),
    ("PV-004", "EMP-02", "MotoRisaralda", "MotoRisaralda Manizales", "Manizales", "Av. Santander # 54-22", "Lun-Sáb 8:30am-6:00pm | Dom Cerrado", "Sí (Bajo/Mediano cc)", "Sí"),
    ("PV-005", "EMP-03", "Motos del Eje", "Motos del Eje Pereira", "Pereira", "Calle 17 # 10-34 Centro", "Lun-Sáb 8:00am-6:00pm | Dom Cerrado", "Sí (Trabajo/Sport)", "Sí"),
    ("PV-006", "EMP-02", "MotoRisaralda", "MotoRisaralda Barranquilla", "Barranquilla", "Calle 72 # 48-90", "Lun-Sáb 8:00am-6:00pm | Dom 9:00am-1:00pm", "Sí (Todas las gamas)", "Sí"),
    ("PV-007", "EMP-02", "MotoRisaralda", "MotoRisaralda Soledad", "Soledad", "Calle 30 # 18-112", "Lun-Sáb 8:00am-6:00pm | Dom Cerrado", "Bajo cita previa", "Sí"),
    ("PV-008", "EMP-02", "MotoRisaralda", "MotoRisaralda Cartagena", "Cartagena", "Av. Pedro de Heredia # 31-50", "Lun-Sáb 8:00am-6:00pm | Dom Cerrado", "Sí (110cc-250cc)", "Sí"),
    ("PV-009", "EMP-02", "MotoRisaralda", "MotoRisaralda Santa Marta", "Santa Marta", "Av. Libertador # 22-40", "Lun-Sáb 8:30am-6:00pm | Dom Cerrado", "Sí (100cc-200cc)", "Sí"),
    ("PV-010", "EMP-02", "MotoRisaralda", "MotoRisaralda Montería", "Montería", "Calle 41 # 12-15", "Lun-Sáb 8:00am-6:00pm | Dom Cerrado", "Sí (Trabajo/Sport)", "Sí"),
    ("PV-011", "EMP-03", "Motos del Eje", "Motos del Eje Bogotá Norte", "Bogotá", "Autopista Norte # 128B-40", "Lun-Sáb 8:30am-6:30pm | Dom 10:00am-2:00pm", "Sí (Todas las gamas)", "Sí"),
    ("PV-012", "EMP-03", "Motos del Eje", "Motos del Eje Bogotá Sur", "Bogotá", "Av. Caracas # 22-60 Sur", "Lun-Sáb 8:00am-6:00pm | Dom 9:00am-1:00pm", "Sí (100cc-250cc)", "Sí"),
    ("PV-013", "EMP-03", "Motos del Eje", "Motos del Eje Bogotá Centro", "Bogotá", "Carrera 30 # 18-05", "Lun-Sáb 8:00am-6:00pm | Dom Cerrado", "Sí (Trabajo/Scooter)", "Sí"),
    ("PV-014", "EMP-03", "Motos del Eje", "Motos del Eje Bogotá Occidente", "Bogotá", "Av. Boyacá # 68-42", "Lun-Sáb 8:30am-6:30pm | Dom 10:00am-2:00pm", "Sí (Sport/Touring)", "Sí"),
    ("PV-015", "EMP-03", "Motos del Eje", "Motos del Eje Soacha", "Soacha", "Autopista Sur # 18-30", "Lun-Sáb 8:00am-6:00pm | Dom 9:00am-1:00pm", "Sí (Trabajo/Enduro)", "Sí"),
]


def _cargar_catalogo_csv() -> list[dict]:
    rows = []
    with open(CATALOGO_CSV, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            rows.append(row)
    return rows


def _fmt_cop(valor_str: str | int | float) -> str:
    val = int(float(valor_str))
    return f"${val:,}".replace(",", ".")


def _build_styles():
    styles = getSampleStyleSheet()
    return {
        "title": ParagraphStyle(
            "TitleCustom", parent=styles["Normal"],
            fontName="Helvetica-Bold", fontSize=16, leading=20, textColor=colors.white
        ),
        "subtitle": ParagraphStyle(
            "SubCustom", parent=styles["Normal"],
            fontName="Helvetica", fontSize=9, leading=12, textColor=colors.HexColor("#CBD5E1")
        ),
        "h2": ParagraphStyle(
            "H2Custom", parent=styles["Normal"],
            fontName="Helvetica-Bold", fontSize=11.5, leading=15,
            textColor=colors.HexColor("#0F172A"), spaceBefore=8, spaceAfter=4
        ),
        "h3": ParagraphStyle(
            "H3Custom", parent=styles["Normal"],
            fontName="Helvetica-Bold", fontSize=9.5, leading=12,
            textColor=colors.HexColor("#1E3A8A"), spaceBefore=5, spaceAfter=2
        ),
        "body": ParagraphStyle(
            "BodyCustom", parent=styles["Normal"],
            fontName="Helvetica", fontSize=8.5, leading=11.5, textColor=colors.HexColor("#1E293B")
        ),
        "cell": ParagraphStyle(
            "CellCustom", parent=styles["Normal"],
            fontName="Helvetica", fontSize=7.2, leading=9.2, textColor=colors.HexColor("#0F172A")
        ),
        "cell_bold": ParagraphStyle(
            "CellBold", parent=styles["Normal"],
            fontName="Helvetica-Bold", fontSize=7.2, leading=9.2, textColor=colors.HexColor("#991B1B")
        ),
        "th": ParagraphStyle(
            "ThCustom", parent=styles["Normal"],
            fontName="Helvetica-Bold", fontSize=7.3, leading=9.3, textColor=colors.white
        ),
    }


def _header_banner(title: str, subtitle: str, width: float, st: dict) -> Table:
    data = [[Paragraph(title, st["title"]), ], [Paragraph(subtitle, st["subtitle"])]]
    t = Table(data, colWidths=[width])
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#0F172A")),
        ("TOPPADDING", (0, 0), (0, 0), 12),
        ("BOTTOMPADDING", (0, 0), (0, 0), 2),
        ("TOPPADDING", (0, 1), (0, 1), 0),
        ("BOTTOMPADDING", (0, 1), (0, 1), 12),
        ("LEFTPADDING", (0, 0), (-1, -1), 14),
        ("RIGHTPADDING", (0, 0), (-1, -1), 14),
    ]))
    return t


def generar_fichas_tecnicas_pdf(output_path: Path) -> None:
    catalogo = _cargar_catalogo_csv()
    st = _build_styles()
    page_size = landscape(letter)  # 11 x 8.5 in = 792 x 612 pt
    margin = 0.4 * inch
    usable_w = page_size[0] - 2 * margin  # ~734.4 pt

    doc = SimpleDocTemplate(
        str(output_path),
        pagesize=page_size,
        leftMargin=margin,
        rightMargin=margin,
        topMargin=0.4 * inch,
        bottomMargin=0.4 * inch,
        title="Catálogo Técnico Extendido de Motocicletas (SKU-001 a SKU-024)",
    )

    story = []
    story.append(_header_banner(
        "CATÁLOGO TÉCNICO Y COMERCIAL EXTENDIDO DE MOTOCICLETAS",
        "Portafolio oficial alineado con core.motocicletas (SKU-001 a SKU-024) • Especificaciones, precios lista, sedes y argumentos de venta",
        usable_w,
        st,
    ))
    story.append(Spacer(1, 10))
    story.append(Paragraph(
        "<b>1. TABLA MAESTRA COMPARATIVA (SKU-001 A SKU-024)</b>",
        st["h2"],
    ))

    # 9 columnas suman exactamente usable_w (734 pt) para cero desbordamientos
    col_widths = [52, 92, 68, 62, 92, 82, 86, 84, 116]  # sum = 734
    headers = [
        Paragraph("SKU", st["th"]),
        Paragraph("Marca / Línea", st["th"]),
        Paragraph("CC / Segmento", st["th"]),
        Paragraph("Precio Lista", st["th"]),
        Paragraph("Potencia / Torque", st["th"]),
        Paragraph("Consumo / Tanque", st["th"]),
        Paragraph("Frenos", st["th"]),
        Paragraph("Asiento / Peso", st["th"]),
        Paragraph("Garantía / Colores", st["th"]),
    ]

    def build_table(rows_subset: list[dict]) -> Table:
        table_data = [headers]
        for r in rows_subset:
            sku = r["sku"]
            sp = SPECS_POR_SKU[sku]
            table_data.append([
                Paragraph(sku, st["cell_bold"]),
                Paragraph(f"<b>{r['marca']}</b><br/>{r['linea']}", st["cell"]),
                Paragraph(f"{r['cilindraje']} cc<br/>{r['segmento']}", st["cell"]),
                Paragraph(f"<b>{_fmt_cop(r['precio_lista'])}</b><br/>({r['unidades_disponibles']} uds)", st["cell"]),
                Paragraph(f"Pot: {sp['potencia']}<br/>Tor: {sp['torque']}", st["cell"]),
                Paragraph(f"{sp['consumo']}<br/>Tanque: {sp['tanque']}", st["cell"]),
                Paragraph(sp["frenos"], st["cell"]),
                Paragraph(f"Asiento: {sp['asiento']}<br/>Peso: {sp['peso']}", st["cell"]),
                Paragraph(f"<b>{sp['garantia']}</b><br/>{sp['colores']}", st["cell"]),
            ])
        tbl = Table(table_data, colWidths=col_widths, repeatRows=1)
        tbl.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1E293B")),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
            ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("TOPPADDING", (0, 0), (-1, -1), 4),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ("LEFTPADDING", (0, 0), (-1, -1), 4),
            ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ]))
        return tbl

    story.append(build_table(catalogo[:12]))
    story.append(PageBreak())
    story.append(Paragraph(
        "<b>1. TABLA MAESTRA COMPARATIVA — CONTINUACIÓN (SKU-013 A SKU-024)</b>",
        st["h2"],
    ))
    story.append(build_table(catalogo[12:]))
    story.append(PageBreak())

    story.append(Paragraph(
        "<b>2. FICHAS COMERCIALES Y ARGUMENTOS DE VENTA POR MODELO</b>",
        st["h2"],
    ))
    story.append(Paragraph(
        "Cada ficha repite el SKU oficial, precio de lista, especificaciones clave, sedes con inventario y argumento comercial para uso directo en asesoría RAG.",
        st["body"],
    ))
    story.append(Spacer(1, 6))

    for r in catalogo:
        sku = r["sku"]
        sp = SPECS_POR_SKU[sku]
        sedes = r["puntos_venta_disponibles"].replace("|", ", ")
        story.append(Paragraph(
            f"{sku} | {r['marca']} {r['linea']} — {_fmt_cop(r['precio_lista'])} ({r['segmento']}, {r['cilindraje']} cc)",
            st["h3"],
        ))
        story.append(Paragraph(
            f"<b>Ficha técnica ({sku}):</b> Potencia {sp['potencia']}, Torque {sp['torque']}, "
            f"Consumo {sp['consumo']}, Tanque {sp['tanque']}, Frenos {sp['frenos']}, "
            f"Altura asiento {sp['asiento']}, Peso {sp['peso']}, Colores: {sp['colores']}. "
            f"<b>Garantía:</b> {sp['garantia']}.<br/>"
            f"<b>Disponibilidad ({sku}):</b> {r['unidades_disponibles']} unidades en sedes {sedes}.<br/>"
            f"<b>Cliente ideal y argumento comercial:</b> {sp['perfil']} {sp['argumento']} "
            f"<b>Alternativas comparables:</b> {sp['alternativas']}",
            st["body"],
        ))
        story.append(Spacer(1, 4))

    doc.build(story)


def generar_sedes_y_faq_pdf(output_path: Path) -> None:
    st = _build_styles()
    page_size = letter  # 8.5 x 11 in = 612 x 792 pt
    margin = 0.5 * inch
    usable_w = page_size[0] - 2 * margin  # 540 pt

    doc = SimpleDocTemplate(
        str(output_path),
        pagesize=page_size,
        leftMargin=margin,
        rightMargin=margin,
        topMargin=0.45 * inch,
        bottomMargin=0.45 * inch,
        title="Red de Sedes, Pruebas de Manejo y FAQ Comercial",
    )

    story = []
    story.append(_header_banner(
        "GUÍA DE SEDES, TEST DRIVE Y MANEJO DE OBJECIONES",
        "Directorio oficial de puntos de venta (PV-001 a PV-015) • Protocolo de citas y respuestas comerciales aprobadas",
        usable_w,
        st,
    ))
    story.append(Spacer(1, 10))
    story.append(Paragraph("<b>1. RED OFICIAL DE CONCESIONARIOS Y PUNTOS DE VENTA (PV-001 A PV-015)</b>", st["h2"]))

    col_w = [46, 78, 92, 62, 108, 96, 58]  # sum = 540
    headers = [
        Paragraph("ID PV", st["th"]),
        Paragraph("Empresa", st["th"]),
        Paragraph("Sede / Dirección", st["th"]),
        Paragraph("Ciudad", st["th"]),
        Paragraph("Horarios de Atención", st["th"]),
        Paragraph("Test Drive", st["th"]),
        Paragraph("Taller", st["th"]),
    ]
    rows = [headers]
    for pv_id, emp_id, emp_nom, pv_nom, ciudad, dir_pv, horario, td, taller in SEDES_DATA:
        rows.append([
            Paragraph(f"{pv_id}<br/>({emp_id})", st["cell_bold"]),
            Paragraph(emp_nom, st["cell"]),
            Paragraph(f"<b>{pv_nom}</b><br/>{dir_pv}", st["cell"]),
            Paragraph(ciudad, st["cell"]),
            Paragraph(horario, st["cell"]),
            Paragraph(td, st["cell"]),
            Paragraph(taller, st["cell"]),
        ])

    tbl = Table(rows, colWidths=col_w, repeatRows=1)
    tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1E293B")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
    ]))
    story.append(tbl)
    story.append(Spacer(1, 10))

    story.append(Paragraph("<b>2. PROTOCOLO DE CITAS, PRUEBAS DE MANEJO (TEST DRIVE) Y SEPARACIÓN</b>", st["h2"]))
    protocolos = [
        ("Requisitos para Test Drive",
         "Presentar cédula de ciudadanía original y licencia de conducción categoría A1 o A2 vigente. "
         "El concesionario facilita casco certificado y chaleco reflectivo para el recorrido guiado."),
        ("Separación y Reserva de Inventario",
         "El cliente puede separar su motocicleta por 72 horas hábiles con un abono desde $300.000 COP "
         "(100% reembolsable si el crédito no resulta aprobado)."),
        ("Tiempos de Alistamiento y Matrícula",
         "Compras de contado con inventario en sede: entrega en 24 a 48 horas hábiles. "
         "Compras financiadas: aprobación digital en 15 minutos y entrega en 2 a 4 días hábiles tras matrícula y SOAT."),
    ]
    for tit, desc in protocolos:
        story.append(Paragraph(f"<b>{tit}:</b> {desc}", st["body"]))
        story.append(Spacer(1, 4))

    story.append(Spacer(1, 6))
    story.append(Paragraph("<b>3. GUÍA DE MANEJO DE OBJECIONES Y PREGUNTAS FRECUENTES (FAQ COMERCIAL)</b>", st["h2"]))

    faqs = [
        ("Objeción: 'La cuota mensual o la tasa de interés está muy alta'",
         "Explicar que con plazos de 36 o 48 meses y abonos extraordinarios semestrales (primas) se reduce "
         "significativamente la cuota mensual. Además, clientes con score superior a 750 acceden a tasa preferencial y primera cuota a 45 días."),
        ("Objeción: 'No tengo cuota inicial en este momento'",
         "Validar preaprobación digital en 15 minutos: clientes con buen puntaje crediticio pueden financiar hasta el 100% "
         "(0% cuota inicial) en planes tradicionales, o iniciar con 10% usando el bono de matrícula/SOAT vigente para reducir el desembolso inicial."),
        ("Objeción: 'No tengo historial crediticio o soy independiente'",
         "Para independientes se solicitan extractos bancarios de los últimos 3 meses y RUT. Para primer crédito sin historial, "
         "se aprueba con cuota inicial del 20% al 30% y soporte de ingresos o codeudor con historial positivo."),
        ("Pregunta frecuente: '¿Qué moto me recomiendan para trabajar / domicilios y ahorrar gasolina?'",
         "Recomendar Bajaj Boxer CT 100 (SKU-007, 240 km/gal, $5.790.000), Hero Eco Deluxe 100 (SKU-021, 235 km/gal, $4.990.000) "
         "o AKT NKD 125 (SKU-017, 160 km/gal, $5.290.000) por su mínimo costo por kilómetro y disponibilidad masiva de repuestos."),
        ("Pregunta frecuente: '¿Reciben mi moto usada como parte de pago?'",
         "Sí, mediante el Plan Retoma / Cambia tu Moto para modelos 2018 en adelante con peritaje gratuito en sede, "
         "otorgando un bono adicional de $300.000 a $800.000 sobre el avalúo comercial."),
        ("Pregunta frecuente: '¿Cómo funciona la garantía y los mantenimientos?'",
         "Todas las sedes cuentan con taller autorizado. Honda y Suzuki/Bajaj/AKT/Hero ofrecen garantías oficiales entre 12 y 48 meses "
         "y durante el mes vigente el cierre efectivo incluye mano de obra gratuita en las primeras 2 revisiones (500 km y 2.500 km)."),
    ]
    for tit, desc in faqs:
        story.append(Paragraph(tit, st["h3"]))
        story.append(Paragraph(desc, st["body"]))
        story.append(Spacer(1, 3))

    doc.build(story)


if __name__ == "__main__":
    PDF_DIR.mkdir(parents=True, exist_ok=True)
    fichas_path = PDF_DIR / "fichas_tecnicas_motos.pdf"
    sedes_path = PDF_DIR / "sedes_y_faq_comercial.pdf"
    generar_fichas_tecnicas_pdf(fichas_path)
    generar_sedes_y_faq_pdf(sedes_path)
    print(f"OK - Generado: {fichas_path} ({fichas_path.stat().st_size} bytes)")
    print(f"OK - Generado: {sedes_path} ({sedes_path.stat().st_size} bytes)")
