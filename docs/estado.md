# Estado

**Última actualización:** 2027-01-01

- **Objetivo:** crear, editar y publicar vídeos con agentes de IA, y llegar a monetizarlos.
- **Fase actual:** 3 de 4, automatizar. Instagram publica un vídeo al día, todavía con el sistema antiguo.
- **Siguiente fase:** 4, escalar.

## Criterio para avanzar

1. Se publica en Instagram desde `mcc`, tras 7 días de prueba junto al sistema actual (OKR-1).
2. El panel está terminado (épica E10).
3. YouTube está conectado (historia 5.9).
4. Miguel ha fijado qué resultados justifican escalar. **Aún no hay cifra.**

## Orden de trabajo

Decidido por Miguel el 2026-12-29:

1. ~~Terminar el reproductor del panel (historia 10.3).~~ Hecho el 2026-12-29.
2. **En curso:** pasar a publicar: 5.1, 5.4, 5.5, 5.6, ensayo en paralelo (5.8) y relevo (5.10). El resto del panel va
   después. Mientras corren los 7 días de ensayo se avanza en el panel con lo que no depende de Miguel: de la historia
   10.4 están la cola, aprobar, rechazar y los impedimentos; falta la firma con huella, que espera a la prueba 10.1.
   De la 10.5 está recortar un vídeo generado, también desde el panel; falta el material real (`mcc edl trim`), que espera a
   las historias 7.9 y 7.10.

Las historias 5.4, 5.5 y 5.6 están construidas y probadas con un servidor falso: `mcc` sabe publicar una vez, resolver
los envíos dudosos, retirar lo caducado, usar la reserva, pararse si la red rechaza la clave y anotar los resultados.
La cuenta real sigue apagada en `mcc`. El ensayo en paralelo (5.8) empezó el 2026-12-31 con el sí de Miguel; el primer
día completo es el 1 de enero y hacen falta 7 limpios seguidos. Las órdenes
del relevo (5.10) están construidas: comprobar si se puede, encender, apagar y volver atrás. Ninguna autoriza a
encender la cuenta: eso lo decide Miguel con el informe de los 7 días.

Antes del relevo falta, además de su sí:

- Los 7 días limpios y el ensayo de subida.
- Comprobar la credencial con `mcc doctor --online --execute`, que hoy consta como `unknown`.
- Medir cuánto tarda en verse en una máquina lo que escribe la otra.
- Que no quede nada pendiente en la cola antigua: lo que siga en ella no puede salir con `mcc`. Desde ese día los vídeos
  se hacen con `mcc`, también la reserva.
- Escribir la referencia de la prueba del corte simulado, que aún no consta. Las de los dos vídeos rehechos y las
  mediciones están en [decisiones](decisions.md).
- Que `mcc migrate relief-check` dé la cuenta por lista: rutina antigua parada con `PAUSA`, `mcc migrate legacy`
  repetido, ningún envío dudoso y 4 horas sin nada previsto.

## Lo que espera a Miguel

- [Prueba 5.1](initiative-content-creator/tickets/epic-publishing/tickets/spike-meta-app-two-accounts.md): Meta da acceso
  con la cuenta actual (comprobado el 2026-12-30). Quedan la segunda cuenta, si se quiere, y el permiso de estadísticas
  `instagram_manage_insights`, que hace falta para medir visitas (historia 5.6): sin él se guardan
  vacías. Con él puesto hay que repetir la comparación con el sistema antiguo.
- Ensayo en paralelo (5.8): el sí al único ensayo de subida contra la cuenta real.
- [Prueba 10.1](initiative-content-creator/tickets/epic-dashboard/tickets/spike-agent-session.md): en su ordenador. De
  ella dependen la firma con huella (10.4) y las historias 10.6 y 10.7.
- La cifra del punto 4.

Las bandas de cada OKR están en la [iniciativa](initiative-content-creator/initiative-content-creator.md#okrs); aquí no
se copian. Actualiza este archivo al cambiar de fase, de orden o al resolverse algo que espera a Miguel.
