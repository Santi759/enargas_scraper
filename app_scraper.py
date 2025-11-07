import os
import time
import json
import csv
import pandas as pd
import customtkinter as ctk
from tkinter import messagebox, filedialog
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.firefox.service import Service
from webdriver_manager.firefox import GeckoDriverManager
from bs4 import BeautifulSoup


# ======================================================
# CONFIGURACIÓN INICIAL DE TKINTER
# ======================================================
ctk.set_appearance_mode("light")
ctk.set_default_color_theme("blue")

app = ctk.CTk()
app.title("Consulta de Patente - ENARGAS")
app.geometry("600x650")


# ======================================================
# VARIABLES GLOBALES
# ======================================================
driver = None
wait = None
resultado_actual = None
URL_INICIO = "https://www.enargas.gob.ar/secciones/gas-natural-comprimido/consulta-dominio.php"


# ======================================================
# FUNCIONES DE SCRAPING
# ======================================================
def inicializar_driver():
    """Inicializa el navegador Firefox con Selenium."""
    global driver, wait
    try:
        log("Iniciando navegador Firefox...")
        service = Service(GeckoDriverManager().install())
        driver = webdriver.Firefox(service=service)
        driver.implicitly_wait(10)
        wait = WebDriverWait(driver, 15)
        log("Navegador iniciado correctamente ✅")
    except Exception as e:
        log(f"Error al iniciar el navegador: {e}")
        messagebox.showerror("Error", "No se pudo iniciar el navegador.")
        driver = None


def extraer_datos_oblea(patente):
    """Extrae datos de la web de ENARGAS según la patente ingresada."""
    log(f"\n--- Procesando patente: {patente} ---")
    datos_finales = {"Patente": patente, "Estado": "Pendiente"}

    try:
        driver.get(URL_INICIO)
        campo_patente = driver.find_element(By.ID, "dominio")
        boton_consultar = driver.find_element(By.ID, "consulta-op")

        campo_patente.send_keys(patente)
        boton_consultar.click()

        # Esperar a que aparezca la tabla principal
        wait.until(EC.presence_of_element_located((By.CLASS_NAME, "tablesaw-row-zebra")))

        # Extraer el HTML principal
        html_principal = driver.page_source
        soup_principal = BeautifulSoup(html_principal, "html.parser")
        article_tabla = soup_principal.find("article", {"id": "tabla"})

        if not article_tabla:
            datos_finales["Estado"] = "Sin resultados para esta patente."
            return datos_finales

        # Abrir el detalle (segunda ventana)
        ventanas_antes = driver.window_handles
        selector_ultimo_boton = "//tbody/tr[last()]/td[last()]"

        try:
            boton_detalle = wait.until(EC.presence_of_element_located((By.XPATH, selector_ultimo_boton)))
            driver.execute_script("arguments[0].click();", boton_detalle)

            wait.until(EC.number_of_windows_to_be(len(ventanas_antes) + 1))
            time.sleep(2)
            ventanas_despues = driver.window_handles
            driver.switch_to.window(ventanas_despues[-1])
        except Exception as e_click:
            log(f"Error al abrir detalle: {e_click}")
            datos_finales["Estado"] = f"Error: {str(e_click)}"
            if len(driver.window_handles) > len(ventanas_antes):
                driver.close()
                driver.switch_to.window(ventanas_antes[0])
            return datos_finales

        # Extraer datos del detalle
        wait.until(EC.presence_of_element_located((By.CLASS_NAME, "pec-detalle")))
        html_detalle = driver.page_source
        soup_detalle = BeautifulSoup(html_detalle, "html.parser")

        datos_detalle = {}
        paneles = soup_detalle.find_all("div", {"class": "well well-sm col-xs-12"})
        for panel in paneles:
            items = panel.find_all("small")
            for item in items:
                etiqueta = item.find("strong").text.strip().replace(":", "")
                valor = item.text.replace(item.find("strong").text, "").strip()
                datos_detalle[etiqueta.replace(" ", "_")] = valor

        # Extraer tablas adicionales y guardarlas como JSON
        for table_id in ["tablareg", "tablacil", "tablavalcil"]:
            well_table = soup_detalle.find("div", {"id": table_id})
            if well_table:
                df_temp = pd.read_html(str(well_table))[0].dropna(axis=1, how="all")
                df_temp.columns = df_temp.columns.map(lambda x: x.replace(" ", "_").replace(".", ""))
                datos_detalle[f"{table_id}_JSON"] = df_temp.to_json(orient="records")

        # Actualizar los datos finales
        datos_finales.update(datos_detalle)
        datos_finales["Estado"] = "Completado ✅"

        # Cerrar ventana secundaria y volver a la principal
        driver.close()
        driver.switch_to.window(ventanas_despues[0])
        return datos_finales

    except Exception as e:
        log(f"ERROR inesperado: {e}")
        datos_finales["Estado"] = f"Error: {str(e)}"
        if len(driver.window_handles) > 1:
            driver.close()
            driver.switch_to.window(driver.window_handles[0])
        return datos_finales


# ======================================================
# FUNCIONES DE EXPORTACIÓN Y FORMATEO
# ======================================================
def exportar_resultados(datos, patente):
    """Guarda los resultados tanto en TXT como en CSV (ambos completos y legibles)."""
    carpeta = "resultados"
    os.makedirs(carpeta, exist_ok=True)

    timestamp = time.strftime("%Y%m%d_%H%M%S")

    # -------------------------------
    # EXPORTAR A TXT FORMATEADO
    # -------------------------------
    nombre_txt = os.path.join(carpeta, f"resultado_{patente}_{timestamp}.txt")

    headers = list(datos.keys())
    col_widths = [max(len(str(k)), len(str(datos[k]))) + 2 for k in headers]

    with open(nombre_txt, "w", encoding="utf-8") as f:
        f.write("RESULTADO DE CONSULTA DE PATENTE\n")
        f.write("=" * sum(col_widths) + "\n")

        # Encabezados
        for h, w in zip(headers, col_widths):
            f.write(f"{h:<{w}}")
        f.write("\n" + "-" * sum(col_widths) + "\n")

        # Datos
        for h, w in zip(headers, col_widths):
            f.write(f"{str(datos[h]):<{w}}")
        f.write("\n" + "=" * sum(col_widths) + "\n")

        # Agregar los JSONs legibles al final
        for k, v in datos.items():
            if k.endswith("_JSON"):
                f.write(f"\n\n--- {k} ---\n")
                try:
                    f.write(json.dumps(json.loads(v), indent=4, ensure_ascii=False))
                except:
                    f.write(str(v))

    log(f"✅ TXT guardado en: {nombre_txt}")

    # -------------------------------
    # EXPORTAR A CSV COMPLETO
    # -------------------------------
    nombre_csv = os.path.join(carpeta, f"resultado_{patente}_{timestamp}.csv")

    # Tomamos todas las claves posibles (incluso las JSON)
    headers_csv = sorted(list(datos.keys()))

    with open(nombre_csv, "w", newline="", encoding="utf-8-sig") as csvfile:
        writer = csv.DictWriter(csvfile, fieldnames=headers_csv, delimiter=";")
        writer.writeheader()
        writer.writerow({k: datos.get(k, "") for k in headers_csv})

    log(f"✅ CSV guardado en: {nombre_csv}")


# ======================================================
# FUNCIONES DE INTERFAZ GRÁFICA
# ======================================================
def log(texto):
    """Muestra mensajes en el panel de log."""
    text_log.configure(state="normal")
    text_log.insert("end", texto + "\n")
    text_log.see("end")
    text_log.configure(state="disabled")
    app.update()


def ejecutar_scraping():
    """Ejecuta el scraping principal y guarda los resultados."""
    global resultado_actual
    patente = entry_patente.get().strip().upper()
    if not patente:
        messagebox.showwarning("Advertencia", "Ingrese una patente antes de continuar.")
        return

    log(f"\nConsultando patente: {patente}")
    boton_enviar.configure(state="disabled")

    if not driver:
        inicializar_driver()

    datos = extraer_datos_oblea(patente)
    resultado_actual = datos
    mostrar_resultado(datos)
    exportar_resultados(datos, patente)

    boton_enviar.configure(state="normal")


def mostrar_resultado(datos):
    """Muestra los resultados formateados dentro de la interfaz."""
    text_resultado.configure(state="normal")
    text_resultado.delete("1.0", "end")

    headers = list(datos.keys())
    col_widths = [max(len(str(k)), len(str(datos[k]))) + 2 for k in headers]

    linea_superior = "=" * sum(col_widths)
    linea_media = "-" * sum(col_widths)

    text_resultado.insert("end", linea_superior + "\n")
    for h, w in zip(headers, col_widths):
        text_resultado.insert("end", f"{h:<{w}}")
    text_resultado.insert("end", "\n" + linea_media + "\n")

    for h, w in zip(headers, col_widths):
        text_resultado.insert("end", f"{str(datos[h]):<{w}}")
    text_resultado.insert("end", "\n" + linea_superior + "\n")

    text_resultado.configure(state="disabled")


def exportar_csv_manual():
    """Permite exportar manualmente el último resultado a CSV."""
    global resultado_actual
    if not resultado_actual:
        messagebox.showinfo("Sin datos", "No hay resultados para exportar.")
        return

    archivo = filedialog.asksaveasfilename(
        defaultextension=".csv",
        filetypes=[("Archivos CSV", "*.csv")],
        title="Guardar como CSV"
    )

    if archivo:
        headers = sorted(list(resultado_actual.keys()))
        with open(archivo, "w", newline="", encoding="utf-8-sig") as csvfile:
            writer = csv.DictWriter(csvfile, fieldnames=headers, delimiter=";")
            writer.writeheader()
            writer.writerow({k: resultado_actual.get(k, "") for k in headers})

        messagebox.showinfo("Éxito", f"Archivo guardado correctamente en:\n{archivo}")


def cerrar_app():
    """Cierra correctamente el programa y el navegador."""
    if driver:
        driver.quit()
    app.destroy()


# ======================================================
# INTERFAZ GRÁFICA
# ======================================================
label_titulo = ctk.CTkLabel(app, text="Consulta de Patente", font=("Arial", 22, "bold"))
label_titulo.pack(pady=20)

label_patente = ctk.CTkLabel(app, text="Ingrese patente:")
label_patente.pack()

entry_patente = ctk.CTkEntry(app, placeholder_text="ABC123", width=200)
entry_patente.pack(pady=10)

boton_enviar = ctk.CTkButton(app, text="Consultar", width=200, command=ejecutar_scraping)
boton_enviar.pack(pady=10)

text_log = ctk.CTkTextbox(app, width=520, height=120, state="disabled")
text_log.pack(pady=10)

label_result = ctk.CTkLabel(app, text="Resultado de la búsqueda:")
label_result.pack(pady=5)

text_resultado = ctk.CTkTextbox(app, width=520, height=180, state="disabled")
text_resultado.pack(pady=5)

boton_exportar = ctk.CTkButton(app, text="Exportar a CSV", width=200, command=exportar_csv_manual)
boton_exportar.pack(pady=10)

app.protocol("WM_DELETE_WINDOW", cerrar_app)
app.mainloop()
