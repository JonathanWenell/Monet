# Native file dialog metadata

KIO's file delegate has its own text margins in addition to the widget style's
padding. Some styles recompute the size hint and discard those margins, so
automatically sized Size and Date columns still clip their contents. The patch
measures the same text rectangle as painting and reserves the missing width.
It applies only to horizontal metadata cells; filenames and icon grids retain
their normal sizing and wrapping.

The image rebuilds the installed distribution's exact KIO source RPM, preserves
the corresponding source, checks runtime package identities and exported ABI,
and replaces only `libKF6KIOWidgets`. Image previews use the existing native
thumbnail generator; Monet seeds useful picker icon sizes independently of
Dolphin's view settings.
