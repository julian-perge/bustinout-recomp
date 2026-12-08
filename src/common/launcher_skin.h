#pragma once

#include <string>

#include "app/app.h"

namespace launcher_skin {

bool Picture(const char* name, const app::DiscFiles& disc, app::Picture& out);
bool Style(const app::DiscFiles& disc, std::string& rcss);

}  // namespace launcher_skin
