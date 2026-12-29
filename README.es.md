<p align="center"><a href="./README.md">简体中文</a> · <a href="./README.en.md">English</a> · <a href="./README.ja.md">日本語</a> · <a href="./README.ko.md">한국어</a> · <strong>Español</strong></p>

<h1 align="center">Yunjian · 云鉴</h1>

<p align="center">Compara tus suscripciones de Clash a lo largo del tiempo y elige una ruta principal y otras de respaldo para la IA.</p>

<p align="center"><a href="https://github.com/oooing/node-quality/releases/download/v0.9.1/Yunjian_0.9.1_x64-setup.exe"><strong>Descargar para Windows x64 · V0.9.1</strong></a> · <a href="./docs/guide.zh-CN.md">Guía de uso (en chino)</a> · <a href="https://github.com/oooing/node-quality/releases/tag/v0.9.1">Notas de la versión</a></p>

## Yunjian en 90 segundos

https://github.com/user-attachments/assets/7930371c-90ff-44c1-9e6a-79c88ee72d86

<p align="center"><sub>Audio en chino mandarín · Subtítulos en español</sub> · <a href="https://github.com/oooing/node-quality/releases/download/v0.9.1/Yunjian-90s-1080p.mp4">Descargar el original en 1080p (en chino)</a> · <a href="./docs/subtitles/Yunjian.es.srt">Subtítulos en español (SRT)</a></p>

## ¿Qué suscripción renovarías?

En el vídeo, un nodo de Xinghe responde en apenas 28 ms, pero la conexión se corta varias veces por la noche. Al comparar los últimos siete días de las tres suscripciones, la mejor opción cambia según busques estabilidad o una IP de salida de bajo riesgo.

| ¿Qué te interesa? | Cómo compararlo | Resultado del vídeo |
| --- | --- | --- |
| Una conexión estable por la noche | Ordena por calidad y revisa los aciertos al primer intento, la variación de la latencia y los cortes. | Haiwan gana con 98,2 puntos. |
| Una IP de salida de bajo riesgo | Pureza de la IP = 100 − riesgo según IPPure. Cuanto más alta, mejor. | Songlin gana con 96,5 puntos. |
| Un equilibrio entre ambas | Puntuación de la suscripción = (calidad + 2 × pureza) ÷ 3. | Songlin gana con 95,9 puntos. |

Las suscripciones y las IP del vídeo son ejemplos ficticios. Puedes comparar nodos o suscripciones durante **24 horas, 7 días o 30 días**. Abre «怎么算» para ver el cálculo de cada puntuación.

## De la primera prueba al cambio automático de ruta

1. **Comprueba una suscripción.** Elige una de las que Yunjian detecta en Clash Verge Rev y pulsa «检测» (Comprobar). También puedes importar una URL de suscripción o un archivo YAML en «设置 → 线路». Las pruebas se ejecutan en un proceso independiente de Mihomo y mantienen tu ruta activa.
2. **Recopila datos.** Elige qué nodos quieres seguir en «监控 → 监控设置» y activa el monitoreo. Compara proveedores en «订阅» o consulta los reintentos, los cortes y los cambios de IP de cada nodo en «节点».
3. **Prepara el respaldo.** Añade nodos de varias suscripciones a «AI 主备». Arrastra el principal a la primera posición y ordena los demás por prioridad. Elige «仅 AI» (Solo IA) y pulsa «保存并应用» (Guardar y aplicar). La navegación normal conserva sus reglas. «切换记录» muestra cuándo cambió la ruta del PC y cuándo se recuperó.

En el PC necesitas Clash Verge Rev en modo de reglas, reglas de enrutamiento para la IA y un grupo de selección llamado `AI-固定节点`. Yunjian sincroniza el orden. Clash comprueba las rutas, elige la primera alternativa disponible y vuelve a la principal cuando se recupera. También puedes [configurar un NAS QNAP](./docs/guide.zh-CN.md#nas-主备) o [exportar una configuración para Shadowrocket](./docs/guide.zh-CN.md#ipad-和-iphone-小火箭).

## Instalación y actualizaciones

Necesitas Windows 10 u 11 x64 y tu propia suscripción o configuración de nodos. La interfaz de la aplicación está en chino. En «设置 → 更新» puedes buscar actualizaciones o permitir que Yunjian las descargue y verifique en segundo plano. Se instalan al salir de la aplicación. Si la minimizas a la bandeja, el monitoreo continúa.

Las suscripciones, los ajustes y el historial se guardan en tu PC. Las pruebas consumen datos y los servicios de comprobación pueden ver la IP de salida de cada nodo. Evita publicar enlaces de suscripción, códigos QR o registros sin editar.

---

[Informar de un problema](https://github.com/oooing/node-quality/issues) · [Compilar desde el código fuente (en chino)](./docs/guide.zh-CN.md#运行与构建) · [Licencia · GPL-3.0](./LICENSE)
