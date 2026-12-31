<p align="center"><a href="./README.md">简体中文</a> · <a href="./README.en.md">English</a> · <a href="./README.ja.md">日本語</a> · <a href="./README.ko.md">한국어</a> · <strong>Español</strong></p>

<h1 align="center">Yunjian · 云鉴</h1>

<p align="center"><strong>Compara tus suscripciones de Clash a lo largo del tiempo y elige una ruta principal y otras de respaldo para la IA.</strong></p>

<h2 align="center">Yunjian en 90 segundos</h2>

https://github.com/user-attachments/assets/7930371c-90ff-44c1-9e6a-79c88ee72d86

<p align="center">
  <sub>Reproducir en 720p · Audio en chino mandarín · Subtítulos en español</sub><br />
  <a href="https://github.com/oooing/node-quality/releases/download/v0.9.1/Yunjian-90s-1080p.mp4">Descargar el original en 1080p (en chino)</a> · <a href="./docs/subtitles/Yunjian.es.srt">Subtítulos en español (SRT)</a>
</p>

<p align="center">
  <a href="https://github.com/oooing/node-quality/releases/download/v0.9.10/Yunjian_0.9.10_x64-setup.exe"><img src="./docs/media/download.es.png" alt="Descargar para Windows x64" width="235" height="46" /></a>
</p>
<p align="center"><a href="https://github.com/oooing/node-quality/releases/tag/v0.9.10">V0.9.10 · Windows x64</a> · <a href="./docs/guide.zh-CN.md">Guía de uso (en chino)</a> · <a href="https://github.com/oooing/node-quality/issues">Informar de un problema</a></p>

## Responde en 28 ms. ¿Y por la noche?

En el vídeo, el nodo Tokio 03 de Xinghe responde en **28 ms** en una prueba puntual. En siete días, la latencia media es de **83 ms** y el **87,4 %** de las conexiones tiene éxito. Por la noche, la cifra baja al **50 %**. Abre la ficha para comparar la última prueba con el historial.

<p align="center">
  <a href="./docs/media/routes.png"><img src="./docs/media/routes.png" alt="Seis nodos de Xinghe con pureza de la IP, tasa de conexión, latencia media e historial" width="800" /></a>
</p>
<p align="center"><sub>Yunjian V0.9.1 con suscripciones e IP de ejemplo · Haz clic para ampliar</sub></p>

<details>
<summary>Ver los últimos siete días y la última prueba de Tokio 03</summary>

<p align="center">
  <a href="./docs/media/trend.png"><img src="./docs/media/trend.png" alt="Tokio 03 registra 167 pruebas, un 50 % de éxito por la noche y 28 ms en la última prueba" width="436" /></a>
</p>

</details>

## ¿Qué suscripción renovarías?

En «监控», cambia de «节点» (Nodos) a «订阅» (Suscripciones). Compara las últimas **24 horas, 7, 30, 90, 180 o 365 días**. Entre los 18 nodos del vídeo, Haiwan ofrece las conexiones más estables y Songlin las IP de salida de menor riesgo.

<p align="center">
  <a href="./docs/media/subscriptions.png"><img src="./docs/media/subscriptions.png" alt="Calidad de los últimos siete días. Haiwan obtuvo 98,2 puntos, Songlin 94,8 y Xinghe 82." width="780" /></a>
</p>
<p align="center"><sub>Haiwan lidera en calidad. Songlin gana en pureza de IP y en puntuación global.</sub></p>

<details>
<summary>Cómo se calculan la calidad, la pureza de IP y la puntuación global</summary>

| ¿Qué te interesa? | Cómo compararlo | Resultado del vídeo |
| --- | --- | --- |
| Una conexión estable por la noche | Ordena por calidad y revisa los aciertos al primer intento, la variación de la latencia y los cortes. | Haiwan gana con 98,2 puntos. |
| Una IP de salida de bajo riesgo | Pureza de la IP = 100 − riesgo según IPPure. Cuanto más alta, mejor. | Songlin gana con 96,5 puntos. |
| Un equilibrio entre ambas | Puntuación de la suscripción = (calidad + 2 × pureza) ÷ 3 × tasa de conexión. | Songlin gana con 91,5 puntos. |

La calidad y la pureza son promedios de los nodos que tienen cada puntuación. Se incluyen los ceros y se omiten los datos ausentes. «怎么算» muestra el cálculo y el número de nodos. Con la nueva fórmula, Songlin obtiene (94,8 + 2 × 96,5) ÷ 3 × 95,4% ≈ 91,5.

</details>

## Usa otra suscripción como respaldo

Pon Tokio 01 de Haiwan en primer lugar y Osaka 02 de Songlin en segundo. Si Tokio falla, Clash envía las nuevas conexiones que coinciden con las reglas de IA a través de Osaka. Vuelve a Tokio cuando se recupera. Con «仅 AI» (Solo IA), la navegación normal conserva sus reglas.

<p align="center">
  <a href="./docs/media/failover.png"><img src="./docs/media/failover.png" alt="Tokio 01 sigue en primera posición y la línea superior indica que la ruta activa es Osaka 02" width="780" /></a>
</p>
<p align="center"><sub>La ruta activa aparece arriba. La lista conserva el orden de prioridad que elegiste.</sub></p>

<details>
<summary>Ver cómo la conexión pasó de Tokio a Osaka y volvió a Tokio</summary>

<p align="center">
  <a href="./docs/media/switches.png"><img src="./docs/media/switches.png" alt="La ruta principal falló a las 22:12:00 y se recuperó a las 22:14:01. Los cambios de ruta se observaron a las 22:12:04 y a las 22:14:04." width="700" /></a>
</p>

El historial del PC muestra cuándo Clash detectó el fallo y la recuperación, y cuándo Yunjian observó cada cambio de ruta. Los cambios que ocurren con Yunjian cerrado no se registran.

</details>

## Empieza en tres pasos

1. **Comprueba una suscripción.** Elige una de las que detecta Yunjian en Clash Verge Rev y pulsa «检测» (Comprobar). También puedes importar una URL o un archivo YAML en «设置 → 线路». Las pruebas usan un proceso independiente de Mihomo y mantienen tu ruta activa.
2. **Activa el monitoreo.** Selecciona las suscripciones o los nodos en «监控 → 监控设置». Cuando tengas un historial, compara los resultados en «订阅» y pulsa «查看节点» para ver los nodos de un proveedor.
3. **Define la prioridad.** Haz clic derecho en un nodo y elige «加入 AI 主备». Arrastra los nodos para ordenarlos, elige «仅 AI» y «本机 Clash» y pulsa «保存并应用» (Guardar y aplicar).

En el PC necesitas Clash Verge Rev en modo de reglas, reglas de enrutamiento para la IA y un grupo de selección llamado `AI-固定节点`. También puedes [configurar un NAS QNAP](./docs/guide.zh-CN.md#nas-主备) o [exportar una configuración para Shadowrocket](./docs/guide.zh-CN.md#ipad-和-iphone-小火箭).

## Instalación y actualizaciones

Necesitas Windows 10 u 11 x64 y tu propia suscripción o configuración de nodos. La interfaz de la aplicación está en chino. En «设置 → 更新» puedes buscar actualizaciones o permitir que Yunjian las descargue y verifique en segundo plano. Se instalan al salir de la aplicación. Si la minimizas a la bandeja, el monitoreo continúa.

Las suscripciones, los ajustes y el historial se guardan en tu PC. Las pruebas consumen datos y los servicios de comprobación pueden ver la IP de salida de cada nodo. Evita publicar enlaces de suscripción, códigos QR o registros sin editar.

---

<p align="center"><a href="https://github.com/oooing/node-quality/releases/download/v0.9.10/Yunjian_0.9.10_x64-setup.exe">Descargar para Windows x64</a> · <a href="https://github.com/oooing/node-quality/releases/tag/v0.9.10">Notas de la versión</a> · <a href="./docs/guide.zh-CN.md#运行与构建">Compilar desde el código fuente (en chino)</a> · <a href="./LICENSE">Licencia · GPL-3.0</a></p>
