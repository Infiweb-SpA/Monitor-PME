/**
 * Paleta global EduGest PME.
 *
 * Cinco familias de marca + remapeo de las familias heredadas.
 * Los neutros `gray` se derivan de Onyx con shades ajustados para contraste;
 * `white`/`black` se anclan a los extremos de Onyx. No se usan colores externos.
 */
(function () {
    var palette = {
        "onyx": {
            "50": "#f4f1f2",
            "100": "#e9e2e4",
            "200": "#d3c5ca",
            "300": "#bca9af",
            "400": "#a68c95",
            "500": "#906f7a",
            "600": "#735962",
            "700": "#564349",
            "800": "#3a2c31",
            "900": "#1d1618",
            "950": "#141011"
        },
        "charcoal-blue": {
            "50": "#f1f2f4",
            "100": "#e3e4e8",
            "200": "#c7c9d1",
            "300": "#abafba",
            "400": "#8f94a3",
            "500": "#73798c",
            "600": "#5c6170",
            "700": "#454954",
            "800": "#2e3038",
            "900": "#17181c",
            "950": "#101114"
        },
        "lavender-mist": {
            "50": "#f3eff5",
            "100": "#e7e0eb",
            "200": "#d0c0d8",
            "300": "#b8a1c4",
            "400": "#a182b0",
            "500": "#89629d",
            "600": "#6e4f7d",
            "700": "#523b5e",
            "800": "#37273f",
            "900": "#1b141f",
            "950": "#130e16"
        },
        "lime-moss": {
            "50": "#f4fbe9",
            "100": "#e9f8d3",
            "200": "#d2f1a7",
            "300": "#bcea7b",
            "400": "#a5e250",
            "500": "#8fdb24",
            "600": "#72af1d",
            "700": "#568415",
            "800": "#39580e",
            "900": "#1d2c07",
            "950": "#141f05"
        },
        "green": {
            "50": "#f0faeb",
            "100": "#e0f5d6",
            "200": "#c2eaae",
            "300": "#a3e085",
            "400": "#85d55d",
            "500": "#66cb34",
            "600": "#52a22a",
            "700": "#3d7a1f",
            "800": "#295115",
            "900": "#14290a",
            "950": "#0e1c07"
        }
    };

    var onyx = palette["onyx"];
    var charcoalBlue = palette["charcoal-blue"];
    var lavenderMist = palette["lavender-mist"];
    var limeMoss = palette["lime-moss"];
    var green = palette["green"];

    // Mantiene la API `gray-*`, pero con shades de Onyx ajustados para legibilidad.
    var readableGray = {
        "50": onyx["50"],
        "100": onyx["100"],
        "200": onyx["200"],
        "300": onyx["300"],
        "400": onyx["600"],  // texto secundario legible
        "500": onyx["600"],  // texto secundario legible
        "600": onyx["700"],
        "700": onyx["800"],
        "800": onyx["900"],
        "900": onyx["950"],
        "950": onyx["950"]
    };

    // Remapeo de familias usadas por las vistas y componentes actuales.
    var aliases = {
        // Principales / acciones
        "indigo": lavenderMist,
        "purple": lavenderMist,
        "violet": lavenderMist,
        "fuchsia": lavenderMist,
        "pink": lavenderMist,
        "rose": lavenderMist,
        "red": lavenderMist,       // sin rojo externo: acento crítico en Lavender Mist
        "orange": limeMoss,
        "amber": limeMoss,
        "yellow": limeMoss,        // sin amarillo externo: aviso en Lime Moss
        "lime": limeMoss,

        // Información / acentos
        "blue": charcoalBlue,
        "sky": charcoalBlue,
        "cyan": charcoalBlue,
        "teal": charcoalBlue,
        "emerald": green,

        // Neutros heredados
        "slate": onyx,
        "zinc": onyx,
        "neutral": onyx,
        "stone": onyx
    };

    // `green` pertenece a la paleta y no requiere alias.
    var colors = Object.assign({}, palette, aliases, {
        "gray": readableGray,
        "white": onyx["50"],
        "black": onyx["950"],
        "transparent": "transparent",
        "current": "currentColor"
    });

    if (window.tailwind) {
        window.tailwind.config = {
            theme: {
                extend: {
                    colors: colors
                }
            }
        };
    }
})();
