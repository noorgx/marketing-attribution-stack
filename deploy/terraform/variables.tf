variable "project" { type = string }
variable "region" {
  type    = string
  default = "europe-west3"
}
variable "bq_location" {
  type    = string
  default = "EU"
}
variable "image" {
  type        = string
  description = "attrib image in Artifact Registry, e.g. europe-west3-docker.pkg.dev/<project>/attrib/attrib:<sha>"
}
variable "allowed_origins" {
  type    = list(string)
  default = []
}
variable "ads_accounts" {
  type        = string
  default     = ""
  description = "google_ads:123-456-7890,meta_ads:act_123"
}
variable "ga4_measurement_id" {
  type    = string
  default = ""
}
variable "meta_pixel_id" {
  type    = string
  default = ""
}
variable "alert_email" {
  type    = string
  default = ""
}
variable "enable_sgtm" {
  type    = bool
  default = true
}
