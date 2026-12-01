# EvacuaTech — Mejoras implementadas (versión mejorada)

Cambios reales en código, interfaz y lógica. Compatible con tu base SQLite y el flujo de llamadas por voz.

## A. Algoritmos de evacuación (algorithms.py)

1. Modelo de riesgo ampliado
   - Calles inundables x3.5
   - Nodo con incidente Alta +3 km / Media +1 km
   - Nodo con otra alerta activa +1.5 km (congestion)
   - Bloqueo automatico de tramos que tocan gravedad Alta

2. Asignacion multi-refugio por score (distancia + riesgo + capacidad util)
3. Tiempo a pie (4 km/h) o vehiculo (~25 km/h) segun distancia y personas
4. plan_for_alert(..., active_nodes=...) tiene en cuenta otras emergencias
5. suggest_blocked_by_type sugiere tramos a cerrar

## B. Replanificacion global (app.py)

- Ruta: POST /replanificar-todo
- Boton en el panel: "Replanificar todas por prioridad"
- Orden: atrapados -> incendio -> sismo -> deslizamiento -> inundacion
- Las reservas de ciudadanos se respetan

## C. Informe / PDF (templates/informe.html)

- Ruta: GET /alerta/<id>/informe
- Boton en cada llamada: "Informe / PDF"
- Usar Imprimir -> Guardar como PDF del navegador

## D. Panel y mapa

- Toolbar de replanificacion global
- Badge Prioritaria en incendios / atrapados / sismos
- Panel "Rutas activas de evacuacion" bajo el mapa
- Rutas del mapa animadas (linea dorada)
- Alertas ordenadas por urgencia

## E. Recursos (recursos.py)

- Mas items: alimentos, triage, bombas, centro de mando
- priority_score() con peso fuerte por tipo

## Como probar

1. Descomprime el ZIP
2. run_evacuatech.bat
3. Panel: admin / Evacua2026
4. Prueba los botones nuevos y la seccion Mapa
