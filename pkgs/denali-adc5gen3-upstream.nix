# Check-only. Applies two queued iio/adc fixes for qcom-spmi-adc5-gen3 that land
# cleanly on v7.4-rc4 so the real Kbuild can compile the object on AArch64.
#
# This is the module Gen 55 introduces (CONFIG_QCOM_SPMI_ADC5_GEN3=m). It is
# what binds adc@9000 and releases the eight temp-alarm@a00 children from
# devices_deferred, so correctness here decides whether the PMIC thermal zones
# appear at all.
#
#   3d5fc662  reject an empty "reg" property in probe
#   a843e0f7  free the ADC_TM auxiliary-device wrapper in the release callback
#
# a843e0f7 is the substantive one: the wrapper and its tm_props array were
# allocated with devm on the parent ADC device, so they were freed on parent
# detach rather than in the auxiliary device's release callback, while the aux
# device could still be referenced. The fix allocates them plainly, releases
# them (plus of_node_put) in the release callback, and unwinds correctly when
# auxiliary_device_init() or the tm_props allocation fails.
#
# 3d5fc662 is defensive: device_property_count_u32() returning zero elements is
# not an error for the helper, so an empty reg property would previously be
# accepted with num_sdams == 0. It now returns -ENOENT.
#
# Two further queued fixes in this file are ALREADY in rc4 and are excluded
# rather than fuzzed in:
#
#   25d15b41  reuse the IIO device ID for the ADC_TM aux device (custom IDA
#             removed) -- rc4 already calls
#             adc5_gen3_add_aux_tm_device(adc, iio_device_id(indio_dev)).
#   b39f9b4b  share the SDAM0 IRQ with the ADC_TM aux driver -- rc4 already
#             requests it with IRQF_ONESHOT | IRQF_SHARED.
#
# A third queued fix, 097eb5d0 (lock annotations on the mutex helpers), only
# changes __acquires()/__releases() arguments, which expand to nothing outside
# sparse. It is excluded because it cannot change codegen and would make the
# object-diff check meaningless.
#
# Do not splice these into the daily, recovery or Live kernels until runtime
# qualification on the Denali boot.
{ fetchurl }:
let
  patches = [
    {
      # iio: adc: qcom-spmi-adc5-gen3: Reject empty reg property in probe
      rev = "3d5fc6629ce1a906615410a86a5410d2722693ec";
      hash = "sha256-4SDvULd3CTe0m+ID2q+LvXGEOuLNJG02mO9fnXnUYDQ=";
    }
    {
      # iio: adc: qcom-spmi-adc5-gen3: Free TM auxiliary device wrapper in release callback
      rev = "a843e0f73e719bdc8b1bb12252163cb92341a3f0";
      hash = "sha256-pWgxOhW+dkX7+1VIqLDsUE4/vjb5LlNRRoycrJKhuBs=";
    }
  ];
in
builtins.concatStringsSep "\n" (
  map (
    { rev, hash }:
    let
      patch = fetchurl {
        name = "${rev}.patch";
        url = "https://git.kernel.org/pub/scm/linux/kernel/git/next/linux-next.git/patch/?id=${rev}";
        inherit hash;
      };
    in
    "patch --batch --forward --fuzz=0 -p1 < ${patch}"
  ) patches
)
