"""Theme and i18n strings for BattLab-PPK2."""

STR_ES = {
    "app_title": "Battlab PPK2 - Estimador de vida de batería",
    "step1": "1. Batería y salida",
    "step2": "2. Captura activa",
    "step3": "3. Captura sleep",
    "step4": "4. Resultados y optimización",
    "step5": "5. Barrido de descarga",
    "cells_parallel": "Celdas en paralelo",
    "chemistry": "Química (perfil SOC)",
    "capacity_mah": "Capacidad (mAh)",
    "cells": "Celdas",
    "dut_cutoff": "Corte DUT (V)",
    "vout": "Voltaje salida (V)",
    "output": "Salida DUT",
    "output_on": "Encender",
    "output_off": "Apagar",
    "output_on_capture": "Encender salida al capturar",
    "refresh": "Refrescar",
    "connect": "Conectar",
    "disconnect": "Desconectar",
    "status_disconnected": "Desconectado",
    "status_connected": "Conectado",
    "capture_active": "Capturar activa",
    "capture_sleep": "Capturar sleep",
    "stop": "Detener",
    "duration_s": "Duración (s)",
    "trigger_mode": "Disparo por umbral",
    "trigger_source": "Fuente disparo",
    "trigger_source_current": "Umbral (mA)",
    "trigger_level": "Umbral (mA)",
    "use_trigger": "Usar disparo",
    "simulate": "Simulación",
    "sim_mode_banner": "MODO SIMULACIÓN",
    "mode_source": "Source meter (PPK2 alimenta DUT)",
    "mode_ampere": "Ampere meter (fuente externa)",
    "no_shunt": "El PPK2 usa autorango: no hay selector de shunt.",
    "export_active": "Exportar CSV activo",
    "export_sleep": "Exportar CSV sleep",
    "save_profile": "Guardar perfil",
    "load_profile": "Abrir perfil",
    "optimize": "Optimizar",
    "reset": "Reiniciar",
    "captured": "Capturado",
    "optimized": "Optimizado",
    "active_current": "Corriente activa (mA)",
    "active_duration": "Duración activa (s)",
    "sleep_current": "Corriente sleep (mA)",
    "sleep_duration": "Duración sleep (s)",
    "cutoff_v": "Voltaje corte (V)",
    "eff_capacity": "Capacidad efectiva (mAh)",
    "avg_current": "Corriente promedio (mA)",
    "life_hours": "Vida (horas)",
    "life_days": "Vida (días)",
    "soc_chart": "Curva SOC / OCV",
    "active_chart": "Perfil activo",
    "sleep_chart": "Perfil sleep",
    "axis_time_s": "Tiempo (s)",
    "axis_current_ma": "Corriente (mA)",
    "axis_soc": "SOC (%)",
    "axis_voltage_v": "Voltaje (V)",
    "stats": "Estadísticas",
    "avg": "Prom",
    "min": "Mín",
    "max": "Máx",
    "apply_selection_active": "Usar selección en Activo (opt.)",
    "apply_selection_sleep": "Usar selección en Sleep (opt.)",
    "apply_selection_button": "Aplicar a optimizado",
    "cancel": "Cancelar",
    "close": "Cerrar",
    "comparison": "Comparar perfiles",
    "file": "Archivo",
    "help": "Ayuda",
    "help_title": "Ayuda de Battlab PPK2",
    "help_subtitle": "Guía integrada de uso, parámetros, fórmulas y solución de problemas",
    "help_tab_guide": "Guía rápida",
    "help_tab_sweep": "Barrido",
    "help_tab_formulas": "Fórmulas y Perfiles",
    "help_tab_trouble": "Verificación y Problemas",
    "help_tab_glossary": "Glosario",
    "theme_dark": "Oscuro",
    "theme_light": "Claro",
    "lang_es": "ESP",
    "lang_en": "EN",
    "about": "Acerca de",
    "about_title": "Acerca de Battlab PPK2",
    "about_text": (
        "Basado en BattLab-One de Bluebird Labs (MIT).\n"
        "Copyright (c) 2020 Bluebird Labs LLC (código/idea original).\n\n"
        "Esta herramienta controla un Nordic Power Profiler Kit II (PPK2)\n"
        "para medir corriente y estimar la vida de batería usando la misma\n"
        "lógica de SOC/capacidad efectiva del BattLab-One original.\n\n"
        "Nota de medición: si el DUT también está conectado a la PC (debugger,\n"
        "UART), parte de la corriente puede no pasar por el PPK2. Aísla esas\n"
        "líneas o desconecta su alimentación para medir bien."
    ),
    "dut_warning": "Si el DUT también está conectado a la PC (debugger/UART), parte de la corriente no pasa por el PPK2. Aísla esas líneas para medir bien.",
    "dut_warning_long": "Si el DUT también está conectado a la PC (debugger, UART), parte de la corriente puede no pasar por el PPK2. Aísla esas líneas o desconecta su alimentación para medir bien.",
    "dut_warning_title": "Aviso de medición DUT ↔ PC",
    "no_device": "No se encontró PPK2. Conecta el dispositivo o usa modo simulación (--mock).",
    "busy": "Ocupado...",
    "ready": "Listo",
    # Etiquetas compactas para la tabla de resultados (caben a 1366x768)
    "tbl_field": "Campo",
    "tbl_active_ma": "I activa (mA)",
    "tbl_active_s": "t activa (s)",
    "tbl_sleep_ma": "I sleep (mA)",
    "tbl_sleep_s": "t sleep (s)",
    "tbl_cutoff_v": "Corte (V)",
    "tbl_eff_mah": "Cap. efectiva (mAh)",
    "tbl_avg_ma": "I promedio (mA)",
    "tbl_life_h": "Vida (h)",
    "tbl_life_d": "Vida (días)",
    "stats_empty": "Sin datos todavía.",
    "stats_active": "Prom: —   Dur: —\nMín: —   Máx: —",
    "previous_capture": "(captura anterior)",
    "stats_hours": "Horas",
    "stats_days": "Días",
    # Barra de herramientas propia de los gráficos
    "tb_home": "Inicio",
    "tb_zoom": "Zoom",
    "tb_pan": "Pan",
    "tb_save": "Guardar PNG",
    # ---- Barrido de descarga ----
    "sweep_mode": "Modo",
    "sweep_mode_stepped": "Escalonado",
    "sweep_mode_fast": "Rápido",
    "sweep_mode_ramp": "Rampa comprimida",
    "sweep_points": "Puntos",
    "sweep_distribution": "Distribución",
    "sweep_distribution_uniform": "Uniforme",
    "sweep_distribution_cutoff": "Cerca del corte",
    "sweep_active_s": "Captura activa (s)",
    "sweep_sleep_s": "Captura sleep (s)",
    "sweep_settle_s": "Estabilización (s)",
    "sweep_settle_max_s": "Tope estabilización (s)",
    "sweep_settle_auto": "Estabilización automática",
    "sweep_real_sleep_s": "Período real sleep (s)",
    "sweep_drop": "Criterio ESR",
    "sweep_drop_peak": "Corriente pico",
    "sweep_drop_avg": "Corriente promedio",
    "sweep_drop_none": "Ninguna",
    "sweep_start": "Iniciar barrido",
    "sweep_cancel": "Cancelar barrido",
    "sweep_results": "Ver resultados",
    "sweep_brownout": "Buscar brownout",
    "sweep_brownout_apply": "Aplicar a Corte DUT (V)",
    "sweep_emergency": "Parada de emergencia",
    "sweep_voltage_warning": (
        "El barrido fija voltajes durante varios minutos; verifica que tu DUT soporta ese rango."
    ),
    "sweep_fast_warning": (
        "Este modo acelera la dependencia con el voltaje. No reproduce efectos que dependen "
        "del tiempo real (temperatura, recuperación de la batería, desgaste de memoria, "
        "deriva del reloj)."
    ),
    "ramp_start_v": "V inicio (V)",
    "ramp_end_v": "V fin (V)",
    "ramp_speed": "Velocidad (mV/s)",
    "ramp_max_step": "Paso máx. (mV)",
    "ramp_active_period": "Período evento activo (s)",
    "ramp_settle_s": "Estabilización por paso (s)",
    "ramp_restart": "Micro-pasos con stop/restart",
    "ramp_continuous_note": (
        "La rampa avanza en pasos de hasta el maximo y espera la estabilizacion antes de medir. "
        "Una espera larga puede alargar el recorrido."
    ),
    "ramp_speed_warning": (
        "La velocidad supera el máximo recomendado para el período del evento activo."
    ),
    "brownout_title": "Confirmar búsqueda de brownout",
    "brownout_warning": (
        "Llevar el DUT a brownout puede corromper memoria no volátil si escribe en ese momento"
    ),
    "brownout_step_mv": "Paso brownout (mV)",
    "brownout_pause_s": "Pausa brownout (s)",
    "brownout_drop": "Caída relativa",
    "brownout_last_stable": "Último voltaje estable",
    "brownout_event": "Voltaje con evento",
    "brownout_continue": "Continuar",
    "sweep_window_title": "Resultado del barrido",
    "sweep_chart_iv": "I promedio, activa y sleep vs V",
    "sweep_chart_life": "Vida acumulada vs SOC",
    "sweep_summary": "Resumen",
    "sweep_anomaly_list": "Anomalías detectadas",
    "sweep_no_result": "No hay resultado de barrido todavía.",
    "sweep_sent": "Resultado del barrido enviado a Optimizado.",
    "sweep_cancelled": "Barrido cancelado; voltaje y salida restaurados.",
    "sweep_error": "Error en el barrido",
    "sweep_running": "Barrido en curso...",
    "sweep_done": "Barrido completado.",
    "sweep_busy": "Ya hay una operación en curso.",
    "sweep_no_profile": "Selecciona un perfil SOC válido.",
    "sweep_stopping": "Deteniendo barrido; restaurando salida...",
    "sweep_emergency_done": "Parada de emergencia: salida restaurada.",
    "sweep_emergency_status": "Parada de emergencia: voltaje inicial restaurado.",
    "brownout_progress": "Brownout",
    "settle_progress": "Estabilización",
    "point_skipped_progress": "Punto SOC",
    "warnings": "Avisos",
    "tbl_soc": "SOC (%)",
    "tbl_voltage": "V (mV)",
    "tbl_i_avg": "I prom (mA)",
    "tbl_i_active": "I activa (mA)",
    "tbl_i_sleep": "I sleep (mA)",
    "tbl_segment_h": "Tramo (h)",
    "tbl_cum_h": "Acumulado (h)",
    "tbl_anomaly": "Anomalías",
    "sweep_life_h": "Vida integrada (h)",
    "sweep_life_d": "Vida integrada (días)",
    "sweep_simple_h": "Método simple (h)",
    "sweep_diff": "Diferencia (%)",
    "compare_sweep_life_h": "Barrido: vida (h)",
    "compare_sweep_simple_h": "Barrido: simple (h)",
    "compare_sweep_diff": "Barrido: dif. (%)",
    "compare_sweep_brownout": "Brownout (mV)",
    "save_json": "Guardar JSON",
    "save_csv": "Guardar CSV",
    "save_curve_csv": "Guardar curva CSV",
    "sweep_curve_label": "Curva completa rampa",
    "help_guide_blocks": [
        ("1. Flujo de trabajo recomendado",
         "• Conecta el PPK2 al USB y al DUT, pulsa Refrescar y luego Conectar en la barra superior.\n"
         "• En 1. Batería y salida: elige la química (perfil SOC/OCV), capacidad nominal, celdas en serie/paralelo, corte del DUT y voltaje de salida.\n"
         "• Enciende la salida (o marca Encender salida al capturar).\n"
         "• En 2. Captura activa: registra la fase activa (por duración fija o con disparo).\n"
         "• En 3. Captura sleep: registra el estado de bajo consumo.\n"
         "• En 4. Resultados y optimización: compara Capturado vs Optimizado, guarda perfiles o exporta CSV."),
        ("2. Conexión eléctrica y aislamiento del depurador",
         "• En modo Source: conecta VOUT del PPK2 al positivo de alimentación del DUT y GND del PPK2 al retorno (GND) del DUT con cables cortos y firmes.\n"
         "• En modo Ampere: el PPK2 mide en serie la corriente de una fuente externa.\n"
         "• Muy importante — Aísla UART, SWD, USB o programadores: si el DUT comparte otra conexión a la PC, parte de la corriente puede retornar por esa tierra paralela sin pasar por el PPK2, dando lecturas artificialmente bajas."),
        ("3. Barra superior, temas e idioma",
         "• El indicador de estado muestra si el PPK2 está conectado y en qué puerto COM.\n"
         "• Source / Ampere selecciona si el PPK2 alimenta al DUT o mide una fuente externa.\n"
         "• Los selectores ESP | EN y Oscuro | Claro cambian el idioma y la apariencia de toda la interfaz y se guardan automáticamente."),
        ("4. Captura activa y disparo (Umbral o Pines D0–D7)",
         "• Duración (s) fija el tiempo de captura en modo normal.\n"
         "• Usar disparo permite esperar un evento antes de registrar:\n"
         "  - Umbral (mA): disparo por software cuando la corriente supera el umbral configurado; finaliza cuando cae por debajo (80 % del umbral) o por timeout.\n"
         "  - Pin D0–D7: disparo por el bus digital de 8 entradas del PPK2. Inicia en flanco ascendente (bit = 1) y finaliza cuando el pin vuelve a 0 (o por timeout)."),
        ("5. Captura sleep, selección en gráfico y Optimizado",
         "• Pon el firmware del DUT en su estado real de bajo consumo antes de capturar sleep; deja tiempo suficiente para promediar despertares periódicos.\n"
         "• Arrastra sobre cualquier intervalo en las gráficas Activo o Sleep para seleccionar una región y aplicarla a Optimizado.\n"
         "• Optimizado permite probar escenarios hipotéticos de corriente y duración; es una estimación matemática, no una descarga física."),
        ("6. Perfiles, comparación y exportación CSV",
         "• Guardar perfil / Abrir perfil almacena configuración, resultados y curvas decimadas en JSON.\n"
         "• Comparar perfiles abre dos archivos JSON para contrastar autonomía y parámetros.\n"
         "• Exportar CSV activo / sleep guarda las muestras completas con su eje de tiempo para análisis externo."),
    ],
    "help_sweep_blocks": [
        ("Escalonado",
         "Fija un voltaje en cada punto SOC, espera la estabilización y captura corriente activa y sleep. Calcula el promedio con el período real de reposo. Úsalo para dispositivos con estados de actividad y reposo; acortar las capturas reduce el tiempo y puede perder eventos poco frecuentes."),
        ("Elección del modo",
         "Escalonado permite acortar Captura sleep para ahorrar tiempo. El antiguo modo Rápido utilizaba el mismo procedimiento con los mismos tiempos de la GUI y ya no aparece en el selector. Una captura corta puede perder eventos poco frecuentes."),
        ("Rampa comprimida",
         "Recorre V inicio a V fin en pasos de hasta Paso máx. Espera la estabilización antes de medir la corriente total de cada nivel. Úsala para una carga continua, como una resistencia. La velocidad define la pendiente objetivo y una espera larga puede extender el recorrido."),
        ("Puntos, distribución y tiempos de captura",
         "• Puntos define la resolución SOC de la curva.\n"
         "• Uniforme reparte los puntos en SOC; Cerca del corte concentra resolución cerca del voltaje de corte.\n"
         "• Captura activa (s) y Captura sleep (s) son los tiempos efectivamente medidos; Período real sleep (s) pondera el cálculo en Escalonado."),
        ("Estabilización y caída por ESR",
         "• Espera fija pausa tras cambiar voltaje; Estabilización automática vigila variaciones hasta cumplir tolerancia o tope máximo.\n"
         "• Criterio ESR (pico, promedio o ninguna) estima la caída de tensión interna del pack."),
        ("Opciones de rampa",
         "• V inicio y V fin delimitan el recorrido.\n"
         "• Velocidad: 1 mV/s apunta a recorrer 1 mV por segundo en promedio.\n"
         "• Paso máx. limita el cambio entre niveles. Estabilización por paso define la espera antes de medir.\n"
         "• Micro-pasos con stop/restart reinicia la medición en cada cambio de tensión; ayuda con algunos DUTs pero aumenta la duración."),
        ("Brownout y parada de emergencia",
         "• Buscar brownout reduce el voltaje por pasos (Paso brownout y Pausa) hasta detectar una caída relativa de corriente o reinicio. Puede corromper memoria no volátil si el DUT escribe en ese momento.\n"
         "• Parada de emergencia interrumpe el barrido de inmediato y restaura la salida."),
    ],
    "help_formulas_blocks": [
        ("Corriente promedio para dos estados",
         "Escalonado pondera las corrientes por la duración de actividad y el período real de reposo:\n"
         "I_prom = (I_activa × t_activa + I_sleep × t_sleep) / (t_activa + t_sleep)\n"
         "Rampa usa el promedio temporal de las muestras observadas en cada tramo de SOC."),
        ("Voltaje bajo carga y ESR",
         "Para una celda: V_carga ≈ OCV(SOC) − I_ref × ESR (con I_ref en A).\n"
         "Para un pack con celdas en serie y paralelo:\n"
         "V_pack ≈ N_serie × [OCV − (I_ref / 1000) × ESR / N_paralelo]\n"
         "Si eliges criterio Ninguna, no se aplica esta corrección."),
        ("Capacidad efectiva",
         "El perfil determina el SOC aproximado donde la OCV cruza el voltaje de corte:\n"
         "C_efectiva ≈ C_nominal × (1 − SOC_corte / 100) × N_paralelo\n"
         "La autonomía real depende también de temperatura, envejecimiento y perfil de carga."),
        ("Vida simple e integrada",
         "• Método simple: t_horas = C_efectiva (mAh) / I_prom (mA).\n"
         "• Barrido integrado: ΔQ_i = C_nominal × N_paralelo × ΔSOC / 100; Δt_i = ΔQ_i / I_media; T = ΣΔt_i.\n"
         "• Días = horas / 24."),
        ("Estructura de perfiles SOC/OCV (CSV)",
         "Los perfiles viven en la carpeta SOC_profiles junto al ejecutable. El formato base usa columnas:\n"
         "SOC(%), Open Voltage(V), ESR(ohm)\n"
         "Usa coma como separador, punto decimal y valores numéricos ordenados."),
        ("Qué representan las anomalías",
         "Las alertas del barrido se infieren de la traza de corriente (cambios de duración, nivel sleep, picos o caídas bruscas compatibles con reinicios). Son indicios estadísticos para revisar, no una confirmación de reinicio."),
    ],
    "help_trouble_blocks": [
        ("Comprobación rápida con resistencia conocida",
         "Conecta una resistencia de precisión entre VOUT y GND en modo Source a 3,0 V para verificar la lectura (I = V / R):\n"
         "• 1 kΩ @ 3,0 V → 3,0 mA (rango medio)\n"
         "• 10 kΩ @ 3,0 V → 300 µA (bajo consumo)\n"
         "• 100 kΩ @ 3,0 V → 30 µA (corrientes pequeñas)\n"
         "• 1 MΩ @ 3,0 V → 3 µA (corriente muy baja)\n"
         "Es una prueba funcional orientativa (no sustituye calibración metrológica)."),
        ("No aparece el PPK2 / Conecta y se desconecta",
         "Prueba otro cable USB de datos y otro puerto. Cierra nRF Connect u otras aplicaciones que tengan abierto el puerto COM. Pulsa Refrescar y evita abrir el mismo dispositivo desde dos programas."),
        ("El voltaje medido en el DUT es menor al configurado (ej. 3,55 V vs 3,7 V)",
         "El PPK2 NO mide el voltaje de salida: solo reporta corriente (µA) y los 8 bits digitales (D0–D7). El valor en pantalla es el setpoint del regulador, no una lectura real. Bajo carga, la resistencia interna de los shunts de autorango, los cables y la caída del puerto USB provocan una caída de tensión en VOUT. Si necesitas tensión exacta bajo carga, mídela con un multímetro en el DUT o usa modo Ampere con fuente externa."),
        ("La corriente parece demasiado baja",
         "Confirma que el DUT se alimenta desde VOUT/GND y que no existe retorno de corriente por UART, debugger SWD, USB u otra fuente externa."),
        ("La captura o disparo no detecta el evento",
         "Aumenta Duración (s), revisa si seleccionaste Umbral (mA) o el pin digital correcto (D0–D7), y verifica que la salida esté encendida y el evento ocurra dentro del timeout."),
        ("La estimación de vida no coincide / El barrido causa reinicios",
         "Revisa capacidad, celdas en serie/paralelo, voltaje de corte, perfil SOC/OCV y tiempos de fase. Si el barrido reinicia el DUT, detén la prueba, restaura un voltaje estable y ajusta el rango de tensión o brownout."),
        ("Seguridad y buenas prácticas",
         "• Verifica polaridad y voltaje antes de pulsar Encender.\n"
         "• Apaga la salida antes de cambiar cables o resistencias.\n"
         "• No dejes pruebas de barrido o brownout sin supervisión."),
    ],
    "help_glossary_blocks": [
        ("DUT", "Device Under Test — Dispositivo bajo prueba cuya corriente se mide."),
        ("PPK2", "Nordic Semiconductor Power Profiler Kit II — Medidor de corriente y fuente programable (800–5000 mV, hasta 100 kSPS) con 8 entradas digitales."),
        ("SOC", "State of Charge — Estado de carga de la batería expresado en porcentaje (0–100 %)."),
        ("OCV", "Open Circuit Voltage — Voltaje en circuito abierto del perfil de batería."),
        ("ESR", "Equivalent Series Resistance — Resistencia serie equivalente interna de la celda."),
        ("Brownout", "Caída de tensión suficiente para provocar reinicio o funcionamiento inestable del DUT."),
        ("Source / Ampere", "Source: el PPK2 alimenta al DUT y mide su corriente. Ampere: el PPK2 mide en serie con una fuente externa."),
        ("D0–D7", "Bus de 8 pines digitales de entrada del PPK2 utilizables como disparo hardware por flanco ascendente."),
        ("FakePPK2", "Simulador integrado (--mock) para pruebas y demostraciones sin hardware conectado."),
    ],
}

STR_EN = {
    "app_title": "Battlab PPK2 - Battery Life Estimator",
    "step1": "1. Battery & Output",
    "step2": "2. Active Capture",
    "step3": "3. Sleep Capture",
    "step4": "4. Results & Optimization",
    "step5": "5. Discharge Sweep",
    "cells_parallel": "Parallel cells",
    "chemistry": "Chemistry (SOC profile)",
    "capacity_mah": "Capacity (mAh)",
    "cells": "Cells",
    "dut_cutoff": "DUT cutoff (V)",
    "vout": "Output voltage (V)",
    "output": "DUT Output",
    "output_on": "Turn ON",
    "output_off": "Turn OFF",
    "output_on_capture": "Turn output ON on capture",
    "refresh": "Refresh",
    "connect": "Connect",
    "disconnect": "Disconnect",
    "status_disconnected": "Disconnected",
    "status_connected": "Connected",
    "capture_active": "Capture active",
    "capture_sleep": "Capture sleep",
    "stop": "Stop",
    "duration_s": "Duration (s)",
    "trigger_mode": "Threshold trigger",
    "trigger_source": "Trigger source",
    "trigger_source_current": "Threshold (mA)",
    "trigger_level": "Threshold (mA)",
    "use_trigger": "Use trigger",
    "simulate": "Simulation",
    "sim_mode_banner": "SIMULATION MODE",
    "mode_source": "Source meter (PPK2 powers DUT)",
    "mode_ampere": "Ampere meter (external supply)",
    "no_shunt": "PPK2 uses auto-ranging: there is no shunt selector.",
    "export_active": "Export active CSV",
    "export_sleep": "Export sleep CSV",
    "save_profile": "Save profile",
    "load_profile": "Open profile",
    "optimize": "Optimize",
    "reset": "Reset",
    "captured": "Captured",
    "optimized": "Optimized",
    "active_current": "Active current (mA)",
    "active_duration": "Active duration (s)",
    "sleep_current": "Sleep current (mA)",
    "sleep_duration": "Sleep duration (s)",
    "cutoff_v": "Cutoff voltage (V)",
    "eff_capacity": "Effective capacity (mAh)",
    "avg_current": "Average current (mA)",
    "life_hours": "Life (hours)",
    "life_days": "Life (days)",
    "soc_chart": "SOC / OCV Curve",
    "active_chart": "Active Profile",
    "sleep_chart": "Sleep Profile",
    "axis_time_s": "Time (s)",
    "axis_current_ma": "Current (mA)",
    "axis_soc": "SOC (%)",
    "axis_voltage_v": "Voltage (V)",
    "stats": "Statistics",
    "avg": "Avg",
    "min": "Min",
    "max": "Max",
    "apply_selection_active": "Use selection in Active (opt.)",
    "apply_selection_sleep": "Use selection in Sleep (opt.)",
    "apply_selection_button": "Apply to optimized",
    "cancel": "Cancel",
    "close": "Close",
    "comparison": "Compare profiles",
    "file": "File",
    "help": "Help",
    "help_title": "Battlab PPK2 Help",
    "help_subtitle": "Built-in guide covering workflow, parameters, formulas, and troubleshooting",
    "help_tab_guide": "Quick Guide",
    "help_tab_sweep": "Sweep",
    "help_tab_formulas": "Formulas & Profiles",
    "help_tab_trouble": "Check & Troubleshooting",
    "help_tab_glossary": "Glossary",
    "theme_dark": "Dark",
    "theme_light": "Light",
    "lang_es": "ESP",
    "lang_en": "EN",
    "about": "About",
    "about_title": "About Battlab PPK2",
    "about_text": (
        "Based on BattLab-One by Bluebird Labs (MIT).\n"
        "Copyright (c) 2020 Bluebird Labs LLC (original code/concept).\n\n"
        "This tool controls a Nordic Power Profiler Kit II (PPK2)\n"
        "to measure current and estimate battery life using the same\n"
        "SOC/effective-capacity logic as the original BattLab-One.\n\n"
        "Measurement note: if the DUT is also connected to the PC (debugger,\n"
        "UART), part of the current may bypass the PPK2. Isolate those\n"
        "lines or disconnect their supply for accurate measurements."
    ),
    "dut_warning": "If the DUT is also connected to the PC (debugger/UART), part of the current bypasses the PPK2. Isolate those lines for accurate readings.",
    "dut_warning_long": "If the DUT is also connected to the PC (debugger, UART), part of the current may bypass the PPK2. Isolate those lines or disconnect their supply for accurate measurements.",
    "dut_warning_title": "DUT ↔ PC Measurement Warning",
    "no_device": "No PPK2 found. Connect the device or use simulation mode (--mock).",
    "busy": "Busy...",
    "ready": "Ready",
    "tbl_field": "Field",
    "tbl_active_ma": "I active (mA)",
    "tbl_active_s": "t active (s)",
    "tbl_sleep_ma": "I sleep (mA)",
    "tbl_sleep_s": "t sleep (s)",
    "tbl_cutoff_v": "Cutoff (V)",
    "tbl_eff_mah": "Eff. cap. (mAh)",
    "tbl_avg_ma": "I average (mA)",
    "tbl_life_h": "Life (h)",
    "tbl_life_d": "Life (days)",
    "stats_empty": "No data yet.",
    "stats_active": "Avg: —   Dur: —\nMin: —   Max: —",
    "previous_capture": "(previous capture)",
    "stats_hours": "Hours",
    "stats_days": "Days",
    "tb_home": "Home",
    "tb_zoom": "Zoom",
    "tb_pan": "Pan",
    "tb_save": "Save PNG",
    "sweep_mode": "Mode",
    "sweep_mode_stepped": "Stepped",
    "sweep_mode_fast": "Fast",
    "sweep_mode_ramp": "Compressed ramp",
    "sweep_points": "Points",
    "sweep_distribution": "Distribution",
    "sweep_distribution_uniform": "Uniform",
    "sweep_distribution_cutoff": "Near cutoff",
    "sweep_active_s": "Active capture (s)",
    "sweep_sleep_s": "Sleep capture (s)",
    "sweep_settle_s": "Settle (s)",
    "sweep_settle_max_s": "Max settle (s)",
    "sweep_settle_auto": "Auto settle",
    "sweep_real_sleep_s": "Real sleep period (s)",
    "sweep_drop": "ESR criterion",
    "sweep_drop_peak": "Peak current",
    "sweep_drop_avg": "Average current",
    "sweep_drop_none": "None",
    "sweep_start": "Start sweep",
    "sweep_cancel": "Cancel sweep",
    "sweep_results": "View results",
    "sweep_brownout": "Find brownout",
    "sweep_brownout_apply": "Apply to DUT Cutoff (V)",
    "sweep_emergency": "Emergency stop",
    "sweep_voltage_warning": (
        "The sweep sets voltages for several minutes; verify your DUT supports that range."
    ),
    "sweep_fast_warning": (
        "This mode accelerates voltage dependence. It does not reproduce real-time effects "
        "(temperature, battery recovery, memory wear, clock drift)."
    ),
    "ramp_start_v": "Start V (V)",
    "ramp_end_v": "End V (V)",
    "ramp_speed": "Speed (mV/s)",
    "ramp_max_step": "Max step (mV)",
    "ramp_active_period": "Active event period (s)",
    "ramp_settle_s": "Settling per step (s)",
    "ramp_restart": "Micro-steps with stop/restart",
    "ramp_continuous_note": (
        "The ramp advances in steps up to the maximum and settles before measuring. "
        "Long settling times may extend the sweep."
    ),
    "ramp_speed_warning": (
        "Speed exceeds the recommended maximum for the active event period."
    ),
    "brownout_title": "Confirm brownout search",
    "brownout_warning": (
        "Driving the DUT to brownout may corrupt non-volatile memory if writing at that moment"
    ),
    "brownout_step_mv": "Brownout step (mV)",
    "brownout_pause_s": "Brownout pause (s)",
    "brownout_drop": "Relative drop",
    "brownout_last_stable": "Last stable voltage",
    "brownout_event": "Event voltage",
    "brownout_continue": "Continue",
    "sweep_window_title": "Sweep Result",
    "sweep_chart_iv": "Avg, active and sleep I vs V",
    "sweep_chart_life": "Cumulative life vs SOC",
    "sweep_summary": "Summary",
    "sweep_anomaly_list": "Detected anomalies",
    "sweep_no_result": "No sweep result yet.",
    "sweep_sent": "Sweep result sent to Optimized.",
    "sweep_cancelled": "Sweep cancelled; voltage and output restored.",
    "sweep_error": "Sweep error",
    "sweep_running": "Sweep running...",
    "sweep_done": "Sweep completed.",
    "sweep_busy": "An operation is already in progress.",
    "sweep_no_profile": "Select a valid SOC profile.",
    "sweep_stopping": "Stopping sweep; restoring output...",
    "sweep_emergency_done": "Emergency stop: output restored.",
    "sweep_emergency_status": "Emergency stop: initial voltage restored.",
    "brownout_progress": "Brownout",
    "settle_progress": "Settling",
    "point_skipped_progress": "SOC Point",
    "warnings": "Warnings",
    "tbl_soc": "SOC (%)",
    "tbl_voltage": "V (mV)",
    "tbl_i_avg": "I avg (mA)",
    "tbl_i_active": "I active (mA)",
    "tbl_i_sleep": "I sleep (mA)",
    "tbl_segment_h": "Segment (h)",
    "tbl_cum_h": "Cumulative (h)",
    "tbl_anomaly": "Anomalies",
    "sweep_life_h": "Integrated life (h)",
    "sweep_life_d": "Integrated life (days)",
    "sweep_simple_h": "Simple method (h)",
    "sweep_diff": "Difference (%)",
    "compare_sweep_life_h": "Sweep: life (h)",
    "compare_sweep_simple_h": "Sweep: simple (h)",
    "compare_sweep_diff": "Sweep: diff. (%)",
    "compare_sweep_brownout": "Brownout (mV)",
    "save_json": "Save JSON",
    "save_csv": "Save CSV",
    "save_curve_csv": "Save curve CSV",
    "sweep_curve_label": "Full ramp curve",
    "help_guide_blocks": [
        ("1. Recommended workflow",
         "• Connect the PPK2 to USB and the DUT, click Refresh, then Connect in the top bar.\n"
         "• In 1. Battery & Output: select chemistry (SOC/OCV profile), nominal capacity, series/parallel cells, DUT cutoff, and output voltage.\n"
         "• Turn output ON (or check Turn output ON on capture).\n"
         "• In 2. Active Capture: record the active phase (fixed duration or triggered).\n"
         "• In 3. Sleep Capture: record the low-power state.\n"
         "• In 4. Results & Optimization: compare Captured vs Optimized, save profiles, or export CSV."),
        ("2. Wiring & isolating the debugger",
         "• Source mode: connect PPK2 VOUT to DUT positive supply and PPK2 GND to DUT return (GND) using short, solid leads.\n"
         "• Ampere mode: the PPK2 measures current in series with an external power supply.\n"
         "• Important — Isolate UART, SWD, USB, or programmers: if the DUT shares another ground path to the PC, part of the current bypasses the PPK2 and readings will be artificially low."),
        ("3. Top bar, theme & language",
         "• The status indicator shows whether the PPK2 is connected and on which COM port.\n"
         "• Source / Ampere selects whether the PPK2 powers the DUT or measures an external supply.\n"
         "• The ESP | EN and Dark | Light switches change language and appearance across the entire UI and are saved automatically."),
        ("4. Active capture & triggers (Threshold or Pins D0–D7)",
         "• Duration (s) sets the capture length in normal mode.\n"
         "• Use trigger waits for an event before recording:\n"
         "  - Threshold (mA): software trigger when current exceeds the threshold; stops when it drops below (80% of threshold) or on timeout.\n"
         "  - Pin D0–D7: triggers on the PPK2 8-pin digital input bus. Starts on rising edge (bit = 1) and stops when the pin returns to 0 (or on timeout)."),
        ("5. Sleep capture, chart selection & Optimized",
         "• Put the DUT firmware in its real low-power sleep state before capturing sleep; allow enough time to average periodic wakeups.\n"
         "• Drag across any interval on the Active or Sleep chart to select a region and apply it to Optimized.\n"
         "• Optimized lets you test hypothetical currents and durations; it is a mathematical estimate, not a physical discharge."),
        ("6. Profiles, comparison & CSV export",
         "• Save profile / Open profile stores settings, results, and decimated curves in JSON.\n"
         "• Compare profiles loads two JSON files side by side.\n"
         "• Export active / sleep CSV saves full sample arrays with timestamps for external analysis."),
    ],
    "help_sweep_blocks": [
        ("Stepped",
         "Sets a voltage at each SOC point, waits for settling, and captures active and sleep current. It weights the average using the real sleep period. Use it for devices with active and sleep states. Short captures save time but may miss infrequent events."),
        ("Choosing a mode",
         "Stepped lets you shorten Sleep capture to save time. The former Fast mode used the same procedure with the same GUI times and has been removed from the selector. Short captures may miss infrequent events."),
        ("Compressed ramp",
         "Sweeps from Start V to End V in steps up to Max step. Each step settles before measuring total current. Use it for continuous loads such as a resistor. Speed sets the target slope and long settling times may extend the sweep."),
        ("Points, distribution & capture times",
         "• Points sets the SOC curve resolution.\n"
         "• Uniform spaces points evenly in SOC; Near cutoff concentrates resolution near the cutoff voltage.\n"
         "• Active capture (s) and Sleep capture (s) are actual measurement times; Real sleep period (s) weights Stepped calculations."),
        ("Settling & ESR drop",
         "• Fixed wait pauses after each voltage change; Auto settle monitors variations until tolerance or max settle is reached.\n"
         "• ESR criterion (peak, average, or none) estimates internal pack voltage drop."),
        ("Ramp options",
         "• Start V and End V define the sweep range.\n"
         "• Speed: 1 mV/s targets an average change of 1 mV per second.\n"
         "• Max step limits the voltage change between levels. Settling per step sets the wait before measurement.\n"
         "• Micro-steps with stop/restart restarts measurement on each voltage step; helps some DUTs at the cost of extra duration."),
        ("Brownout & emergency stop",
         "• Find brownout steps voltage down (Brownout step and Pause) until a relative current drop or reset is detected. May corrupt non-volatile memory if the DUT is writing.\n"
         "• Emergency stop aborts the sweep immediately and restores output."),
    ],
    "help_formulas_blocks": [
        ("Two-state average current",
         "Stepped weights currents by active duration and the real sleep period:\n"
         "I_avg = (I_active × t_active + I_sleep × t_sleep) / (t_active + t_sleep)\n"
         "Ramp uses the time average of samples observed in each SOC bin."),
        ("Loaded voltage & ESR",
         "For a single cell: V_load ≈ OCV(SOC) − I_ref × ESR (with I_ref in A).\n"
         "For a pack with series and parallel cells:\n"
         "V_pack ≈ N_series × [OCV − (I_ref / 1000) × ESR / N_parallel]\n"
         "Selecting None disables this correction."),
        ("Effective capacity",
         "The profile determines the approximate SOC where OCV crosses cutoff:\n"
         "C_eff ≈ C_nominal × (1 − SOC_cutoff / 100) × N_parallel\n"
         "Real-world battery life also depends on temperature, aging, and load profile."),
        ("Simple vs integrated life",
         "• Simple method: t_hours = C_eff (mAh) / I_avg (mA).\n"
         "• Integrated sweep: ΔQ_i = C_nominal × N_parallel × ΔSOC / 100; Δt_i = ΔQ_i / I_mean; T = ΣΔt_i.\n"
         "• Days = hours / 24."),
        ("SOC/OCV profile format (CSV)",
         "Profiles live in the SOC_profiles folder next to the executable. Base format uses columns:\n"
         "SOC(%), Open Voltage(V), ESR(ohm)\n"
         "Use comma separators, decimal points, and ordered numeric values."),
        ("What anomalies represent",
         "Sweep alerts are inferred from the current trace (duration shifts, sleep-level shifts, spikes, or sharp drops consistent with resets). They are statistical indicators to inspect, not definitive proof of a reset."),
    ],
    "help_trouble_blocks": [
        ("Quick check with a known resistor",
         "Connect a precision resistor between VOUT and GND in Source mode at 3.0 V to verify readings (I = V / R):\n"
         "• 1 kΩ @ 3.0 V → 3.0 mA (mid range)\n"
         "• 10 kΩ @ 3.0 V → 300 µA (low power)\n"
         "• 100 kΩ @ 3.0 V → 30 µA (small currents)\n"
         "• 1 MΩ @ 3.0 V → 3 µA (very low current)\n"
         "This is a functional sanity check (not a metrological calibration)."),
        ("PPK2 not listed / Connects and disconnects",
         "Try another USB data cable and port. Close nRF Connect or other apps holding the COM port. Click Refresh and avoid opening the same device from two programs."),
        ("Voltage at the DUT is lower than configured (e.g. 3.55 V vs 3.7 V)",
         "The PPK2 does NOT measure its output voltage: it only reports current (µA) and the 8 digital bits (D0–D7). The displayed voltage is the regulator setpoint, not a real reading. Under load, internal auto-range shunt resistance, lead resistance, and USB voltage drop reduce VOUT. If you need exact voltage under load, measure it at the DUT with a multimeter or use Ampere mode with an external supply."),
        ("Current reads too low",
         "Confirm the DUT is powered from VOUT/GND and no parallel ground return exists via UART, SWD debugger, USB, or another supply."),
        ("Capture or trigger misses the event",
         "Increase Duration (s), check whether Threshold (mA) or the right digital pin (D0–D7) is selected, and verify output is ON and the event occurs within the timeout."),
        ("Life estimate mismatch / Sweep causes resets",
         "Check capacity, series/parallel cells, cutoff voltage, SOC/OCV profile, and phase durations. If the sweep resets the DUT, stop it, restore a stable voltage, and adjust the voltage range or brownout settings."),
        ("Safety & best practices",
         "• Verify polarity and voltage before clicking Turn ON.\n"
         "• Turn output OFF before changing leads or resistors.\n"
         "• Do not leave sweep or brownout tests unattended."),
    ],
    "help_glossary_blocks": [
        ("DUT", "Device Under Test — The target device whose current is being measured."),
        ("PPK2", "Nordic Semiconductor Power Profiler Kit II — Programmable source/ammeter (800–5000 mV, up to 100 kSPS) with 8 digital inputs."),
        ("SOC", "State of Charge — Remaining battery charge expressed as a percentage (0–100%)."),
        ("OCV", "Open Circuit Voltage — Unloaded battery voltage from the SOC profile."),
        ("ESR", "Equivalent Series Resistance — Internal equivalent series resistance of the cell."),
        ("Brownout", "Voltage drop sufficient to trigger a DUT reset or unstable operation."),
        ("Source / Ampere", "Source: PPK2 powers the DUT and measures current. Ampere: PPK2 measures in series with an external supply."),
        ("D0–D7", "8-pin digital input bus on the PPK2 usable as a rising-edge hardware trigger."),
        ("FakePPK2", "Built-in simulator (--mock) for testing and demos without physical hardware."),
    ],
}

_CURRENT_LANG = "es"
STR = dict(STR_ES)


def get_language() -> str:
    return _CURRENT_LANG


def set_language(lang: str) -> str:
    global _CURRENT_LANG
    _CURRENT_LANG = "en" if str(lang).lower() == "en" else "es"
    STR.clear()
    STR.update(STR_EN if _CURRENT_LANG == "en" else STR_ES)
    return _CURRENT_LANG

# Color palette (dark)
COLORS = {
    "bg": "#1e1f22",
    "panel": "#2b2d31",
    "panel_alt": "#232428",
    "border": "#3a3d42",
    "text": "#e6e6e6",
    "muted": "#a8adb7",
    "accent": "#4cc9f0",  # cyan/blue accent
    "accent2": "#7ee787",
    "danger": "#ff6b6b",
    "warn": "#f7c948",
    "plot_bg": "#1a1b1e",
    "plot_fg": "#d7dce3",
    "grid": "#3a3d42",
    # Buttons
    "primary": "#1f6aa5",
    "primary_hover": "#175a8c",
    "on_primary": "#ffffff",
    "neutral": "#5f6368",
    "neutral_hover": "#4d5157",
    "on_neutral": "#ffffff",
    "green": "#2d7a4b",
    "green_hover": "#256342",
    "on_green": "#ffffff",
    "red": "#8a3a3a",
    "red_hover": "#6f2e2e",
    "on_red": "#ffffff",
    # Segmented control
    "seg_selected": "#1f5d8a",
    "seg_selected_hover": "#246b9e",
    "seg_unselected": "#3a3d42",
    "seg_unselected_hover": "#474b51",
    "seg_text": "#e6e6e6",
    # Plot toolbar (dark background, light text)
    "toolbar_bg": "#232428",
    "toolbar_fg": "#e6e6e6",
    "toolbar_hover": "#3a3d42",
    "toolbar_active_bg": "#4cc9f0",
    "toolbar_active_fg": "#10171d",
    "tooltip_bg": "#333333",
    "tooltip_fg": "#eeeeee",
}

LIGHT_COLORS = {
    "bg": "#f3f4f6",
    "panel": "#ffffff",
    "panel_alt": "#eef1f5",
    "border": "#c9d1dc",
    "text": "#1f2328",
    "muted": "#4b5563",
    "accent": "#005ea8",
    "accent2": "#146c2e",
    "danger": "#b71c1c",
    "warn": "#7a4b00",
    "plot_bg": "#ffffff",
    "plot_fg": "#1f2328",
    "grid": "#c9d1dc",
    # Buttons
    "primary": "#005ea8",
    "primary_hover": "#004a85",
    "on_primary": "#ffffff",
    "neutral": "#5c5f66",
    "neutral_hover": "#4b4e54",
    "on_neutral": "#ffffff",
    "green": "#1f6b3f",
    "green_hover": "#185632",
    "on_green": "#ffffff",
    "red": "#9b2c2c",
    "red_hover": "#7d2323",
    "on_red": "#ffffff",
    # Segmented control (shared dark text -> light selected background)
    "seg_selected": "#b7d3ee",
    "seg_selected_hover": "#a5c7e8",
    "seg_unselected": "#e4e9f0",
    "seg_unselected_hover": "#d5dde8",
    "seg_text": "#1f2328",
    # Plot toolbar (light background, dark text)
    "toolbar_bg": "#eef1f5",
    "toolbar_fg": "#1f2328",
    "toolbar_hover": "#d7dee8",
    "toolbar_active_bg": "#005ea8",
    "toolbar_active_fg": "#ffffff",
    "tooltip_bg": "#2b2d31",
    "tooltip_fg": "#eeeeee",
}
