# Llamada por voz en EvacuaTech

**Quien llama (celular):** abre `/alerta`, pulsa LLAMAR, permite el micrófono y solo habla. No hay formulario.
**Operador (panel):** contesta, habla con la persona y llena él mismo el reporte; al guardar, el celular pasa solo a la pantalla de seguimiento.

## Cómo probar
1. **Dos pestañas en la misma PC:** `run_evacuatech.bat`, abrir `/panel` (operador) y `http://localhost:5000/alerta` (llamante). `localhost` permite micrófono sin https.
2. **Con un celular real (mismo Wi-Fi):** `run_evacuatech_celular.bat`. Abrir en el celular la dirección `https://IP:5000/alerta` que muestra la consola y aceptar el aviso del certificado de prueba. Sin https el celular bloquea el micrófono.
3. **En internet (Render, etc.):** ya viene con https. Definir `EVACUATECH_PROXY=1` y `EVACUATECH_HTTPS=1`.

## Notas
- El audio va directo entre ambos navegadores (WebRTC); el servidor solo pasa los mensajes de conexión.
- Si la red del celular es muy estricta puede no haber audio con STUN público. Solución: servidor TURN y variable `EVACUATECH_ICE`.
- El GPS del celular se envía solo y el panel sugiere el sector más cercano.
- Si el operador recarga el panel durante la llamada, se pierde el audio de esa llamada.
